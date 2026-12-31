"""LEXIA Lecture One-Click Studio Package (modularized in Lv.20)."""
from __future__ import annotations

from core.llm import run_ai_json_task
from core.lecture_studio_pack.catalog import *  # noqa: F401,F403
from core.lecture_studio_pack.corpus import (  # noqa: F401
    _SCRIPTURE_REF_RE,
    _STOPWORDS_KO,
    _NON_NOUN_END_RE,
    _PARTICLE_END_RE,
    _STRUCTURAL_BLOCK_LABELS,
    _clean_quote_line,
    _detect_lecture_domain_theme,
    _is_valid_korean_concept_noun,
    _pick_meaningful_qa_topic,
    lecture_studio_scope,
    _audience_label,
    _resolve_options,
    _normalize_plan_blocks,
    gather_lecture_studio_corpus,
    _extract_pure_nouns_kiwi,
    _extract_cloze_target,
    _pick_distractors,
)
from core.lecture_studio_pack.builders_core import (  # noqa: F401
    _build_lecture_workbook,
    _build_lecture_smallgroup,
    _build_lecture_quiz,
    _build_lecture_timeline,
    _build_lecture_matrix,
    _build_lecture_audio,
    _build_lecture_mindmap,
    _build_lecture_slides,
    _build_lecture_cuecard,
)
from core.lecture_studio_pack.builders_ministry import (  # noqa: F401
    _build_lecture_devotional,
    _build_lecture_illustration,
    _build_lecture_qa_prep,
    _build_lecture_glossary,
    _build_lecture_liturgy,
    _LECTURE_BUILDERS,
)
from core.lecture_studio_pack.ai_polish import _enhance_with_ai  # noqa: F401
from core.lecture_studio_pack.service import (  # noqa: F401
    get_lecture_studio_customize_meta,
    list_lecture_studio_artifacts,
    generate_lecture_studio_artifact,
)
from core.lecture_studio_pack.exporters import (  # noqa: F401
    _render_html_to_pdf,
    export_lecture_workbook_pdf,
    export_lecture_workbook_docx,
    export_lecture_smallgroup_pdf,
    export_lecture_smallgroup_docx,
    export_lecture_cuecard_pdf,
    export_lecture_cuecard_html,
    _export_simple_a4_pdf,
    export_lecture_devotional_pdf,
    export_lecture_devotional_docx,
    export_lecture_illustration_pdf,
    export_lecture_illustration_docx,
    export_lecture_qa_prep_pdf,
    export_lecture_qa_prep_docx,
    export_lecture_glossary_pdf,
    export_lecture_glossary_docx,
    export_lecture_liturgy_pdf,
    export_lecture_liturgy_docx,
)
