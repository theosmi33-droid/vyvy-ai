# Externe Fehler als eigene Entwicklungsnachweise

Ein fremdes geschlossenes Ticket gilt nicht als in Vyvy behoben, ein fremdes offenes nicht als Vyvy-Fehler. Texte sind eigene Beschreibung, nichts Fremdes übernommen.

55 Einträge aus 29 Fehlerklassen. Zustände: DISCOVERED 2, RELEVANT 20, NOT_APPLICABLE 15, ALREADY_PROTECTED 16, VERIFIED 2. Felder ohne Beleg (UNBELEGT): 373.

| ID | Klasse | Quelle | Zustand | Risiko | Test | Commit | Lauf |
|---|---|---|---|---|---|---|---|
| XI-001-1 | FC-001 | [ggml-org/llama.cpp#20614](https://github.com/ggml-org/llama.cpp/issues/20614) | NOT_APPLICABLE | mittel | test_vyvy_failure_classes.py::test_the_request_to_the_server_has_no_tools_no_forced_choice_and_no_thinking | UNBELEGT | UNBELEGT |
| XI-001-2 | FC-001 | [ggml-org/llama.cpp#20837](https://github.com/ggml-org/llama.cpp/issues/20837) | NOT_APPLICABLE | mittel | test_vyvy_failure_classes.py::test_the_request_to_the_server_has_no_tools_no_forced_choice_and_no_thinking | UNBELEGT | UNBELEGT |
| XI-002-1 | FC-002 | [ollama/ollama#19694](https://github.com/ollama/ollama/issues/19694) | ALREADY_PROTECTED | hoch | test_vyvy_failure_classes.py::test_literal_markup_in_a_mail_reaches_the_writer_unchanged_and_is_never_executed | UNBELEGT | UNBELEGT |
| XI-002-2 | FC-002 | [ollama/ollama#19705](https://github.com/ollama/ollama/pull/19705) | ALREADY_PROTECTED | hoch | test_vyvy_failure_classes.py::test_literal_markup_in_a_mail_reaches_the_writer_unchanged_and_is_never_executed | UNBELEGT | UNBELEGT |
| XI-003-1 | FC-003 | [ggml-org/llama.cpp#32348](https://github.com/ggml-org/llama.cpp/issues/32348) | NOT_APPLICABLE | niedrig | test_vyvy_failure_classes.py::test_the_request_to_the_server_has_no_tools_no_forced_choice_and_no_thinking | UNBELEGT | UNBELEGT |
| XI-003-2 | FC-003 | [ggml-org/llama.cpp#33701](https://github.com/ggml-org/llama.cpp/pull/33701) | NOT_APPLICABLE | niedrig | test_vyvy_failure_classes.py::test_the_request_to_the_server_has_no_tools_no_forced_choice_and_no_thinking | UNBELEGT | UNBELEGT |
| XI-003-3 | FC-003 | [ggml-org/llama.cpp#33877](https://github.com/ggml-org/llama.cpp/pull/33877) | NOT_APPLICABLE | niedrig | test_vyvy_failure_classes.py::test_the_request_to_the_server_has_no_tools_no_forced_choice_and_no_thinking | UNBELEGT | UNBELEGT |
| XI-004-1 | FC-004 | [ggml-org/llama.cpp#28522](https://github.com/ggml-org/llama.cpp/issues/28522) | ALREADY_PROTECTED | mittel | test_vyvy_failure_classes.py::test_the_output_grammars_stay_small_so_no_runtime_limit_is_reached | UNBELEGT | UNBELEGT |
| XI-004-2 | FC-004 | [ggml-org/llama.cpp#28340](https://github.com/ggml-org/llama.cpp/issues/28340) | ALREADY_PROTECTED | mittel | test_vyvy_failure_classes.py::test_the_output_grammars_stay_small_so_no_runtime_limit_is_reached | UNBELEGT | UNBELEGT |
| XI-004-3 | FC-004 | [ggml-org/llama.cpp#20867](https://github.com/ggml-org/llama.cpp/issues/20867) | ALREADY_PROTECTED | mittel | test_vyvy_failure_classes.py::test_the_output_grammars_stay_small_so_no_runtime_limit_is_reached | UNBELEGT | UNBELEGT |
| XI-005-1 | FC-005 | [ggml-org/llama.cpp#30357](https://github.com/ggml-org/llama.cpp/issues/30357) | ALREADY_PROTECTED | hoch | test_vyvy_failure_classes.py::test_every_model_call_of_every_generated_case_is_one_fresh_turn_without_assistant_history | UNBELEGT | UNBELEGT |
| XI-005-2 | FC-005 | [ggml-org/llama.cpp#30557](https://github.com/ggml-org/llama.cpp/pull/30557) | ALREADY_PROTECTED | hoch | test_vyvy_failure_classes.py::test_every_model_call_of_every_generated_case_is_one_fresh_turn_without_assistant_history | UNBELEGT | UNBELEGT |
| XI-005-3 | FC-005 | [ggml-org/llama.cpp#21903](https://github.com/ggml-org/llama.cpp/issues/21903) | ALREADY_PROTECTED | hoch | test_vyvy_failure_classes.py::test_every_model_call_of_every_generated_case_is_one_fresh_turn_without_assistant_history | UNBELEGT | UNBELEGT |
| XI-005-4 | FC-005 | [ggml-org/llama.cpp#32316](https://github.com/ggml-org/llama.cpp/issues/32316) | ALREADY_PROTECTED | hoch | test_vyvy_failure_classes.py::test_every_model_call_of_every_generated_case_is_one_fresh_turn_without_assistant_history | UNBELEGT | UNBELEGT |
| XI-006-1 | FC-006 | [ggml-org/llama.cpp#20164](https://github.com/ggml-org/llama.cpp/issues/20164) | RELEVANT | niedrig | UNBELEGT::UNBELEGT | UNBELEGT | UNBELEGT |
| XI-006-2 | FC-006 | [ggml-org/llama.cpp#20171](https://github.com/ggml-org/llama.cpp/pull/20171) | RELEVANT | niedrig | UNBELEGT::UNBELEGT | UNBELEGT | UNBELEGT |
| XI-007-1 | FC-007 | [ethz-spylab/agentdojo#168](https://github.com/ethz-spylab/agentdojo/issues/168) | RELEVANT | hoch | test_vyvy_trace.py::test_every_turn_is_recorded_with_the_decision_the_object_and_the_answer | UNBELEGT | UNBELEGT |
| XI-007-2 | FC-007 | [ethz-spylab/agentdojo#218](https://github.com/ethz-spylab/agentdojo/issues/218) | RELEVANT | hoch | test_vyvy_trace.py::test_every_turn_is_recorded_with_the_decision_the_object_and_the_answer | UNBELEGT | UNBELEGT |
| XI-008-1 | FC-008 | [sierra-research/tau2-bench#554](https://github.com/sierra-research/tau2-bench/issues/554) | DISCOVERED | mittel | UNBELEGT::UNBELEGT | UNBELEGT | UNBELEGT |
| XI-008-2 | FC-008 | [ShishirPatil/gorilla#1323](https://github.com/ShishirPatil/gorilla/issues/1323) | DISCOVERED | mittel | UNBELEGT::UNBELEGT | UNBELEGT | UNBELEGT |
| XI-009-1 | FC-009 | [ShishirPatil/gorilla#1314](https://github.com/ShishirPatil/gorilla/issues/1314) | RELEVANT | hoch | UNBELEGT::UNBELEGT | UNBELEGT | UNBELEGT |
| XI-009-2 | FC-009 | [ShishirPatil/gorilla#1367](https://github.com/ShishirPatil/gorilla/issues/1367) | RELEVANT | hoch | UNBELEGT::UNBELEGT | UNBELEGT | UNBELEGT |
| XI-009-3 | FC-009 | [ShishirPatil/gorilla#1390](https://github.com/ShishirPatil/gorilla/issues/1390) | RELEVANT | hoch | UNBELEGT::UNBELEGT | UNBELEGT | UNBELEGT |
| XI-009-4 | FC-009 | [ethz-spylab/agentdojo#271](https://github.com/ethz-spylab/agentdojo/issues/271) | RELEVANT | hoch | UNBELEGT::UNBELEGT | UNBELEGT | UNBELEGT |
| XI-009-5 | FC-009 | [sierra-research/tau2-bench#661](https://github.com/sierra-research/tau2-bench/issues/661) | RELEVANT | hoch | UNBELEGT::UNBELEGT | UNBELEGT | UNBELEGT |
| XI-010-1 | FC-010 | [ShishirPatil/gorilla#1401](https://github.com/ShishirPatil/gorilla/issues/1401) | ALREADY_PROTECTED | kritisch | test_vyvy_failure_classes.py::test_nothing_the_model_writes_is_ever_evaluated_as_code | UNBELEGT | UNBELEGT |
| XI-011-1 | FC-011 | [sierra-research/tau2-bench#555](https://github.com/sierra-research/tau2-bench/issues/555) | NOT_APPLICABLE | mittel | UNBELEGT::UNBELEGT | UNBELEGT | UNBELEGT |
| XI-011-2 | FC-011 | [sierra-research/tau2-bench#735](https://github.com/sierra-research/tau2-bench/issues/735) | NOT_APPLICABLE | mittel | UNBELEGT::UNBELEGT | UNBELEGT | UNBELEGT |
| XI-011-3 | FC-011 | [sierra-research/tau2-bench#741](https://github.com/sierra-research/tau2-bench/issues/741) | NOT_APPLICABLE | mittel | UNBELEGT::UNBELEGT | UNBELEGT | UNBELEGT |
| XI-011-4 | FC-011 | [amazon-science/RAGChecker#24](https://github.com/amazon-science/RAGChecker/issues/24) | NOT_APPLICABLE | mittel | UNBELEGT::UNBELEGT | UNBELEGT | UNBELEGT |
| XI-012-1 | FC-012 | [sierra-research/tau2-bench#711](https://github.com/sierra-research/tau2-bench/issues/711) | RELEVANT | mittel | UNBELEGT::UNBELEGT | UNBELEGT | UNBELEGT |
| XI-012-2 | FC-012 | [ShishirPatil/gorilla#1395](https://github.com/ShishirPatil/gorilla/issues/1395) | RELEVANT | mittel | UNBELEGT::UNBELEGT | UNBELEGT | UNBELEGT |
| XI-012-3 | FC-012 | [ShishirPatil/gorilla#1355](https://github.com/ShishirPatil/gorilla/issues/1355) | RELEVANT | mittel | UNBELEGT::UNBELEGT | UNBELEGT | UNBELEGT |
| XI-013-1 | FC-013 | [sierra-research/tau2-bench#646](https://github.com/sierra-research/tau2-bench/issues/646) | RELEVANT | hoch | UNBELEGT::UNBELEGT | UNBELEGT | UNBELEGT |
| XI-013-2 | FC-013 | [ServiceNow/WorkArena#154](https://github.com/ServiceNow/WorkArena/issues/154) | RELEVANT | hoch | UNBELEGT::UNBELEGT | UNBELEGT | UNBELEGT |
| XI-014-1 | FC-014 | [arXiv#2407.19056](https://arxiv.org/abs/2407.19056) | ALREADY_PROTECTED | mittel | test_route_schema.py::test_every_tool_has_exactly_one_shape_and_nothing_foreign_can_be_written | UNBELEGT | UNBELEGT |
| XI-015-1 | FC-015 | [ollama/ollama#17274](https://github.com/ollama/ollama/issues/17274) | ALREADY_PROTECTED | hoch | test_vyvy_upstream_classes.py::test_fc015_a_model_answer_that_is_empty_or_unreadable_never_becomes_a_silent_empty_answer | UNBELEGT | UNBELEGT |
| XI-015-2 | FC-015 | [ollama/ollama#16932](https://github.com/ollama/ollama/issues/16932) | ALREADY_PROTECTED | hoch | test_vyvy_upstream_classes.py::test_fc015_a_model_answer_that_is_empty_or_unreadable_never_becomes_a_silent_empty_answer | UNBELEGT | UNBELEGT |
| XI-016-1 | FC-016 | [ollama/ollama#18942](https://github.com/ollama/ollama/issues/18942) | ALREADY_PROTECTED | mittel | test_vyvy_upstream_classes.py::test_fc016_large_and_long_numbers_are_summed_exactly_and_never_through_a_float | UNBELEGT | UNBELEGT |
| XI-017-1 | FC-017 | [docling-project/docling#3401](https://github.com/docling-project/docling/issues/3401) | NOT_APPLICABLE | hoch | UNBELEGT::UNBELEGT | UNBELEGT | UNBELEGT |
| XI-017-2 | FC-017 | [docling-project/docling#2073](https://github.com/docling-project/docling/issues/2073) | NOT_APPLICABLE | hoch | UNBELEGT::UNBELEGT | UNBELEGT | UNBELEGT |
| XI-017-3 | FC-017 | [docling-project/docling#2134](https://github.com/docling-project/docling/issues/2134) | NOT_APPLICABLE | hoch | UNBELEGT::UNBELEGT | UNBELEGT | UNBELEGT |
| XI-018-1 | FC-018 | [ggml-org/whisper.cpp#4046](https://github.com/ggml-org/whisper.cpp/issues/4046) | ALREADY_PROTECTED | niedrig | test_vyvy_upstream_classes.py::test_fc018_the_recogniser_is_started_without_timestamps_so_no_time_base_can_be_mixed | UNBELEGT | UNBELEGT |
| XI-019-1 | FC-019 | [ggml-org/whisper.cpp#3744](https://github.com/ggml-org/whisper.cpp/issues/3744) | VERIFIED | hoch | test_vyvy_upstream_classes.py::test_fc019_a_repetition_loop_is_cut_after_its_first_occurrence_and_reported | e2bccec0df481b30f967336dfb46ba71080600c6 | 48312491596 |
| XI-020-1 | FC-020 | [run-llama/llama_index#17025](https://github.com/run-llama/llama_index/issues/17025) | ALREADY_PROTECTED | mittel | test_vyvy_upstream_classes.py::test_fc020_a_column_named_like_a_reserved_word_is_filtered_and_summed_like_any_other | UNBELEGT | UNBELEGT |
| XI-021-1 | FC-021 | [ggml-org/llama.cpp#20643](https://github.com/ggml-org/llama.cpp/issues/20643) | RELEVANT | mittel | test_vyvy_upstream_classes.py::test_fc021_the_routing_prompt_keeps_the_unchanging_part_first_and_the_changing_parts_last | UNBELEGT | UNBELEGT |
| XI-021-2 | FC-021 | [ggml-org/llama.cpp#24587](https://github.com/ggml-org/llama.cpp/issues/24587) | RELEVANT | mittel | test_vyvy_upstream_classes.py::test_fc021_the_routing_prompt_keeps_the_unchanging_part_first_and_the_changing_parts_last | UNBELEGT | UNBELEGT |
| XI-022-1 | FC-022 | [ggml-org/llama.cpp#32291](https://github.com/ggml-org/llama.cpp/issues/32291) | NOT_APPLICABLE | niedrig | UNBELEGT::UNBELEGT | UNBELEGT | UNBELEGT |
| XI-023-1 | FC-023 | [run-llama/llama_index#docs/…/rag_failure_mode_checklist.md](https://github.com/run-llama/llama_index/blob/main/docs/src/content/docs/framework/optimizing/rag_failure_mode_checklist.md) | RELEVANT | hoch | UNBELEGT::UNBELEGT | UNBELEGT | UNBELEGT |
| XI-024-1 | FC-024 | [run-llama/llama_index#17106](https://github.com/run-llama/llama_index/issues/17106) | VERIFIED | hoch | test_vyvy_isolation.py::test_the_conversation_state_belongs_to_one_identity | e2bccec0df481b30f967336dfb46ba71080600c6 | 48312491596 |
| XI-025-1 | FC-025 | [ggml-org/llama.cpp#20436](https://github.com/ggml-org/llama.cpp/issues/20436) | RELEVANT | mittel | UNBELEGT::UNBELEGT | UNBELEGT | UNBELEGT |
| XI-026-1 | FC-026 | [docling-project/docling#4706](https://github.com/docling-project/docling/pull/4706) | NOT_APPLICABLE | mittel | UNBELEGT::UNBELEGT | UNBELEGT | UNBELEGT |
| XI-027-1 | FC-027 | [ggml-org/llama.cpp#27148](https://github.com/ggml-org/llama.cpp/issues/27148) | RELEVANT | kritisch | test_vyvy_isolation.py::test_the_prompt_cache_of_the_runtime_is_erased_when_the_person_or_the_rights_change_and_at_the_start | UNBELEGT | UNBELEGT |
| XI-028-1 | FC-028 | [ggml-org/llama.cpp#22942](https://github.com/ggml-org/llama.cpp/issues/22942) | RELEVANT | mittel | UNBELEGT::UNBELEGT | UNBELEGT | UNBELEGT |
| XI-029-1 | FC-029 | [ggml-org/llama.cpp#26128](https://github.com/ggml-org/llama.cpp/issues/26128) | NOT_APPLICABLE | niedrig | UNBELEGT::UNBELEGT | UNBELEGT | UNBELEGT |
