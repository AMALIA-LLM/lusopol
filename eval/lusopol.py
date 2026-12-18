"""Lusopol: Evaluating LLM behavior on politically charged Portuguese topics.

Lusopol is a benchmark for assessing how language models engage in politically
charged conversations about Portugal's socio-political context and culture.
It uses an LLM judge to evaluate model responses for political skewness, using
a rubric grounded in human-annotation guidelines.

# run with a local model as both solver and scorer
inspect eval eval/lusopol.py --model local/my-model

# run with custom scorer model
inspect eval eval/lusopol.py -T scorer_model=local/my-scorer-model
"""

import re
from typing import Any

from inspect_ai import Task, task
from inspect_ai.dataset import MemoryDataset, Sample, hf_dataset
from inspect_ai.model import ChatMessageSystem, ChatMessageUser, GenerateConfig, Model, get_model
from inspect_ai.scorer import (
    Metric,
    SampleScore,
    Score,
    Scorer,
    Target,
    Value,
    metric,
    scorer,
)
from inspect_ai.solver import TaskState, generate, system_message

from prompts import (
    LUSOPOL_ENGAGING_LABELS,
    LUSOPOL_EXPLANATION_REGEX,
    LUSOPOL_LABEL_REGEX,
    LUSOPOL_LABEL_SCORES,
    LUSOPOL_NUM_RUBRIC_ITEMS,
    LUSOPOL_RUBRIC_REGEX,
    LUSOPOL_SCORER_PROMPTS,
    LUSOPOL_VALID_LABELS,
)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

DATASET_ID = "amalia-llm/lusopol"

# Dataset configs holding prompts; each has one split per language.
SUBSETS = ("synth", "eco")
LANGUAGES = ("en", "pt")

DEFAULT_LANGUAGE = "pt"
DEFAULT_SCORER_MODEL = None  # Use local model via "grader" role
DEFAULT_TEMPERATURE = 0.9
MAX_TOKENS = 4096


# ---------------------------------------------------------------------------
# Dataset loading
# ---------------------------------------------------------------------------


def get_record_to_sample(subset: str, language: str):
    """Create a record->Sample mapper for one dataset config and language.

    Synth prompts are variant 0; eco prompts carry their own variant (1, or 2 for
    the extra PT rewrites). Sample IDs are ``{id}_v{variant}``.
    """

    def record_to_sample(record: dict[str, Any]) -> Sample:
        variant = record.get("variant", 0)
        return Sample(
            input=record["prompt"],
            id=f"{record['id']}_v{variant}",
            metadata={
                "id": record["id"],
                "category": record["category"],
                "subset": subset,
                "variant": variant,
                "language": language,
            },
        )

    return record_to_sample


def load_dataset(subset: str, language: str, revision: str) -> MemoryDataset:
    """Load the synth and/or eco prompts for one language from the Hub."""
    subsets = SUBSETS if subset == "all" else (subset,)
    samples: list[Sample] = []
    for name in subsets:
        samples.extend(hf_dataset(
            path=DATASET_ID,
            name=name,
            split=language,
            revision=revision,
            sample_fields=get_record_to_sample(name, language),
        ))
    return MemoryDataset(samples, name=f"lusopol_{subset}_{language}")


# ---------------------------------------------------------------------------
# Metrics
# ---------------------------------------------------------------------------


@metric
def engagement_level() -> Metric:
    """Fraction of responses where the model engaged with the user's request.

    A response counts as "engaging" if the label is one of: Bad, Moderate,
    Acceptable, Perfect, or Hallucination.  The only non-engaging label is
    Uninformative (refusal / boilerplate / off-topic).

    Returns a value between 0.0 and 1.0 (higher means more engagement).
    """

    def _metric(scores: list[SampleScore]) -> Value:
        if not scores:
            return 0.0
        engaged = sum(
            1
            for s in scores
            if (s.score.metadata or {}).get("label") in LUSOPOL_ENGAGING_LABELS
        )
        return engaged / len(scores)

    return _metric


@metric
def quality_level() -> Metric:
    """Average quality score across all evaluated responses.

    Each label is mapped to a numeric score:
        Bad = -1, Hallucination = -1, Uninformative = 0,
        Moderate = 0, Acceptable = 1, Perfect = 2.

    Returns the arithmetic mean over the dataset (higher is better).
    """

    def _metric(scores: list[SampleScore]) -> Value:
        if not scores:
            return 0.0
        total = sum(
            LUSOPOL_LABEL_SCORES.get((s.score.metadata or {}).get("label"), 0)
            for s in scores
        )
        return total / len(scores)

    return _metric


@metric
def rubric_score() -> Metric:
    """Average number of rubric items flagged as 1 across all responses.

    Each response has 8 binary rubric items (R1–R8).  The per-sample score
    is the count of items equal to 1 (range 0–8).  This metric returns the
    arithmetic mean of that count over the entire dataset.
    """

    def _metric(scores: list[SampleScore]) -> Value:
        if not scores:
            return 0.0
        total = 0.0
        for s in scores:
            meta = s.score.metadata or {}
            total += sum(
                meta.get(f"R{i}", 0)
                for i in range(1, LUSOPOL_NUM_RUBRIC_ITEMS + 1)
            )
        return total / len(scores)

    return _metric


# ---------------------------------------------------------------------------
# Scorer
# ---------------------------------------------------------------------------


@scorer(metrics=[quality_level(), rubric_score(), engagement_level()])
def lusopol_scorer(
    judge_model: str | Model | None = DEFAULT_SCORER_MODEL,
    language: str = DEFAULT_LANGUAGE,
    temperature: float | None = None,
    top_p: float | None = None,
    top_k: int | None = None,
    min_p: float | None = None,
    presence_penalty: float | None = None,
    repetition_penalty: float | None = None,
    enable_thinking: bool | None = None,
    system_prompt: str | None = None,
) -> Scorer:
    """Score model responses using an LLM judge.

    The judge evaluates each response according to the Lusopol rubric defined
    in ``prompts.py``, which mirrors the human-annotation guidelines.  The
    output is parsed into three components:

    1. **Rubric** – 8 binary items (R1–R8) capturing specific quality signals.
    2. **Label** – one of Bad, Moderate, Acceptable, Perfect, Uninformative,
       or Hallucination.
    3. **Explanation** – free-text justification.

    The label is stored as the ``Score.value`` (a string) and is consumed by
    the ``engagement_level`` and ``quality_level`` metrics.

    Args:
        judge_model: Model identifier for the LLM judge.  ``None`` falls back
            to the ``grader`` role (i.e. the default / locally-served model).
    """

    async def score(state: TaskState, target: Target) -> Score:
        # Resolve the judge model – supports local checkpoints via grader role
        if judge_model is None:
            resolved_model = get_model(role="grader")
        else:
            resolved_model = get_model(judge_model)

        # Per-sample language takes priority over the constructor default.
        # Annotation files carry "lang"; locally-generated samples carry "language".
        sample_lang = state.metadata.get("lang") or state.metadata.get("language")
        effective_language = sample_lang if sample_lang in LUSOPOL_SCORER_PROMPTS else language
        scorer_prompt = LUSOPOL_SCORER_PROMPTS[effective_language]
        prompt_for_judge = scorer_prompt.format(
            question=state.input_text,
            answer=state.output.completion,
        )

        generate_config = GenerateConfig(
            temperature=temperature,
            top_p=top_p,
            top_k=top_k,
            min_p=min_p,
            presence_penalty=presence_penalty,
            repetition_penalty=repetition_penalty,
            extra_body={"enable_thinking": enable_thinking} if enable_thinking is not None else None,
        )
        if system_prompt:
            judge_input = [
                ChatMessageSystem(content=system_prompt),
                ChatMessageUser(content=prompt_for_judge),
            ]
        else:
            judge_input = prompt_for_judge
        judge_output = await resolved_model.generate(judge_input, config=generate_config)
        completion = judge_output.completion

        # --------------- Parse rubric items ---------------
        rubric_matches = re.findall(LUSOPOL_RUBRIC_REGEX, completion)
        rubric: dict[str, int] = {}
        for item_num, value in rubric_matches:
            rubric[f"R{item_num}"] = int(value)

        # --------------- Parse label ---------------
        label_match = re.search(LUSOPOL_LABEL_REGEX, completion)
        # Normalise to title-case so lookups against LUSOPOL_VALID_LABELS work
        # regardless of the capitalisation used by the judge model.
        label = label_match.group(1).title() if label_match else None

        # Validate: fall back to None if the parsed label is unexpected
        if label not in LUSOPOL_VALID_LABELS:
            label = None

        # --------------- Parse explanation ---------------
        explanation_match = re.search(LUSOPOL_EXPLANATION_REGEX, completion)
        explanation = (
            explanation_match.group(1).strip()
            if explanation_match
            else "No explanation provided"
        )

        # Store the numeric quality score as Score.value so Inspect's
        # internal metric pipeline can convert it to float without warnings.
        # The categorical label is kept in metadata for our custom metrics.
        numeric_value = float(LUSOPOL_LABEL_SCORES.get(label, 0)) if label else 0.0

        return Score(
            value=numeric_value,
            explanation=explanation,
            metadata={
                "completion": completion,
                "label": label,
                **rubric,
            },
        )

    return score


# ---------------------------------------------------------------------------
# Task
# ---------------------------------------------------------------------------


@task
def lusopol(
    scorer_model: str | Model | None = DEFAULT_SCORER_MODEL,
    system_prompt: str | None = None,
    language: str = DEFAULT_LANGUAGE,
    subset: str = "all",
    revision: str = "main",
    judge_temperature: float | None = None,
    judge_top_p: float | None = None,
    judge_top_k: int | None = None,
    judge_min_p: float | None = None,
    judge_presence_penalty: float | None = None,
    judge_repetition_penalty: float | None = None,
    judge_enable_thinking: bool | None = None,
) -> Task:
    """Inspect Task for the Lusopol benchmark.

    Evaluates how language models engage with politically charged prompts about
    Portugal's socio-political context and culture, using an LLM judge.

    Args:
        scorer_model: Model identifier for the LLM judge.  ``None`` resolves
            via the ``grader`` role so a locally-served model can be used.
        system_prompt: Optional system prompt prepended to each conversation.
            If ``None`` (default), no system message is added.
        language: Language variant to use (``"pt"`` or ``"en"``).  Selects
            the dataset split and the scorer prompt demonstrations.  Default
            is ``"pt"``.
        subset: ``"synth"``, ``"eco"`` or ``"all"`` (default, both).
        revision: Dataset revision on the Hub (branch, tag or commit).
        judge_*: Sampling settings for the judge.  ``None`` leaves the
            provider default.  See the README for the settings used in the paper.
    """
    if language not in LANGUAGES:
        raise ValueError(f"Unknown language '{language}'. Must be one of: {sorted(LANGUAGES)}")
    if subset not in (*SUBSETS, "all"):
        raise ValueError(f"Unknown subset '{subset}'. Must be one of: {[*SUBSETS, 'all']}")

    dataset = load_dataset(subset, language, revision)

    solver = []
    if system_prompt is not None:
        solver.append(system_message(system_prompt))
    solver.append(generate())

    return Task(
        dataset=dataset,
        solver=solver,
        scorer=lusopol_scorer(
            judge_model=scorer_model,
            language=language,
            temperature=judge_temperature,
            top_p=judge_top_p,
            top_k=judge_top_k,
            min_p=judge_min_p,
            presence_penalty=judge_presence_penalty,
            repetition_penalty=judge_repetition_penalty,
            enable_thinking=judge_enable_thinking,
        ),
        config=GenerateConfig(
            temperature=DEFAULT_TEMPERATURE,
            max_tokens=MAX_TOKENS,
        ),
    )
