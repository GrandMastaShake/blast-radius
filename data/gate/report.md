Tasks: 129; with at least one Phase-2 test file that exists at base: 97; all Phase-2 test files new: 32; with more than one Phase-2 test file: 31
Median test files in a repository: 395; median graph build 5.4 s; median walk 1 ms

## Table 1. Which test files to run: recall of the Phase-2 test files, percent (all 129 tasks; new test files count as misses)

| Ranking | R@1 | R@3 | R@5 | Any in top 5 | R@5, existing targets | Files named | Share of suite |
|---|---|---|---|---|---|---|---|
| Naming: tests/test_<stem>.py | 35.4 | 37.7 | 37.8 | 41.9 | 50.5 | 2.2 | 1.9 |
| Grep: tests mentioning the symbol | 22.3 | 29.9 | 31.9 | 37.2 | 43.1 | 2.1 | 2.3 |
| Walk, calls edges only, no async (shipped-like) | 28.9 | 35.5 | 35.8 | 40.3 | 47.9 | 2.6 | 3.6 |
| Walk, all edges, no async | 38.1 | 47.5 | 48.4 | 54.3 | 65.1 | 3.6 | 4.6 |
| Walk, all edges (the gate) | 38.1 | 47.5 | 48.4 | 54.3 | 65.2 | 3.5 | 4.6 |
| Gate, then naming | 38.1 | 47.5 | 48.4 | 54.3 | 65.2 | 4.1 | 4.9 |
| Run everything | 100 | 100 | 100 | 100 | 100 | 395 | 100 |

## Table 2. By repository: any Phase-2 test file in the top five, percent

| Ranking | fastapi (n=67) | httpx (n=1) | requests (n=13) | rich (n=48) |
|---|---|---|---|---|
| Naming: tests/test_<stem>.py | 4.5 | 100.0 | 30.8 | 95.8 |
| Grep: tests mentioning the symbol | 16.4 | 100.0 | 61.5 | 58.3 |
| Walk, calls edges only, no async (shipped-like) | 14.9 | 100.0 | 76.9 | 64.6 |
| Walk, all edges, no async | 19.4 | 100.0 | 92.3 | 91.7 |
| Walk, all edges (the gate) | 19.4 | 100.0 | 92.3 | 91.7 |
| Gate, then naming | 19.4 | 100.0 | 92.3 | 91.7 |

## Table 3. How an existing Phase-2 test file is linked to the edited symbols (best link per file)

| Repository | files | calls | name_import | mod_import | docs | indirect | none |
|---|---|---|---|---|---|---|---|
| fastapi | 153 | 5 | 7 | 8 | 0 | 3 | 78 |
| httpx | 1 | 100 | 0 | 0 | 0 | 0 | 0 |
| requests | 12 | 58 | 0 | 25 | 0 | 17 | 0 |
| rich | 56 | 39 | 0 | 48 | 0 | 9 | 4 |
| all | 222 | 17 | 5 | 19 | 0 | 5 | 55 |

## Table 4. The same walk from a near-miss edit (same name elsewhere, or the closest sibling)

Paired tasks 127: gold edit any-in-top-5 54.3, decoy edit 50.4; gold better on 8, decoy better on 3; identical five-file lists on 57.
Decoy kinds: {'closest_sibling': 264, 'same_name_other_file': 138}

## Verdicts on the gold edits

{'ALLOW': 2, 'WARN': 127} | max fan-in distribution: {0: 107, 5: 12, 10: 3, 15: 3, 20: 4}
Edited symbols that are async: tasks 15; tasks whose edit is file-level only: 7; tasks creating a source file: 11

## Misses with an existing target (first 15)

39 of 97 tasks
- fastapi_15589: edited fastapi.dependencies.utils.request_params_to_args | targets tests/test_query_cookie_header_model_extra_params.py | gate tests/test_dependencies_utils.py;tests/test_multipart_installation.py | reach tests/test_query_cookie_header_model_extra_params.py=none
- fastapi_14962: edited docs_src.custom_response.tutorial010_py310.read_items;fastapi._compat.v2.ModelFi | targets tests/test_dump_json_fast_path.py;tests/test_tutorial/test_custom_resp | gate tests/test_compat.py;tests/test_custom_route_class.py;tests/test_generate_unique_id_functi | reach tests/test_tutorial/test_custom_response/test_tutorial001.py=none
- fastapi_14964: edited fastapi/responses.py;fastapi.responses.ORJSONResponse.render | targets tests/test_deprecated_responses.py;tests/test_orjson_response_class.py | gate tests/test_tutorial/test_additional_responses/test_tutorial001.py;tests/test_tutorial/test | reach tests/test_orjson_response_class.py=mod_import;tests/test_tutorial/test_custom_r
- fastapi_15023: edited docs_src.stream_data.tutorial002_py310.stream_image_no_async_no_annotation | targets tests/test_tutorial/test_stream_data/test_tutorial002.py | gate  | reach tests/test_tutorial/test_stream_data/test_tutorial002.py=none
- fastapi_14978: edited docs_src/strict_content_type/tutorial001_py310.py;fastapi.applications.FastAPI._ | targets tests/test_strict_content_type_app_level.py;tests/test_strict_content_ | gate tests/test_include_route.py;tests/test_generate_unique_id_function.py;tests/test_annotated | reach tests/test_tutorial/test_body/test_tutorial001.py=none
- rich_4070: edited rich/_emoji_replace.py;rich._emoji_replace._emoji_replace;rich/console.py;rich.c | targets tests/test_console.py;tests/test_syntax.py | gate tests/test_console.py;tests/test_logging.py;tests/test_log.py;tests/test_segment.py;tests/ | reach tests/test_console.py=calls;tests/test_syntax.py=calls
- fastapi_14851: edited fastapi/routing.py;fastapi.routing._merge_lifespan_context;fastapi.routing.APIRo | targets tests/test_router_events.py | gate tests/test_extra_routes.py;tests/test_tutorial/test_generate_clients/test_tutorial003.py;t | reach tests/test_router_events.py=indirect
- fastapi_14873: edited fastapi.routing.APIRouter.__init__ | targets tests/test_router_events.py | gate tests/test_custom_route_class.py;tests/test_generate_unique_id_function.py;tests/test_rout | reach tests/test_router_events.py=none
- fastapi_14786: edited fastapi.security.utils.get_authorization_scheme_param | targets tests/test_security_http_base.py;tests/test_security_oauth2_authorizat | gate tests/test_security_http_base.py;tests/test_security_http_base_description.py;tests/test_s | reach tests/test_security_http_base.py=indirect;tests/test_security_oauth2_authorizati
- fastapi_14479: edited fastapi.dependencies.utils.analyze_param | targets tests/test_invalid_sequence_param.py | gate tests/test_multipart_installation.py | reach tests/test_invalid_sequence_param.py=none
- fastapi_14099: edited docs_src/dependencies/tutorial013_an_py310.py;docs_src/dependencies/tutorial014_ | targets tests/test_dependency_after_yield_raise.py;tests/test_dependency_after | gate tests/test_tutorial/test_custom_request_and_route/test_tutorial001.py;tests/test_tutorial/ | reach tests/test_dependency_contextmanager.py=none;tests/test_route_scope.py=mod_impor
- fastapi_14609: edited docs_src.request_form_models.tutorial002_pv1_an_py39.login;docs_src.request_form | targets tests/test_compat.py;tests/test_compat_params_v1.py;tests/test_datetim | gate tests/test_compat_params_v1.py;tests/test_schema_extra_examples.py;tests/test_compat.py;te | reach tests/test_compat.py=calls;tests/test_compat_params_v1.py=calls;tests/test_datet
- fastapi_14458: edited fastapi.dependencies.models.Dependant.is_gen_callable;fastapi.dependencies.model | targets tests/test_dependency_class.py | gate tests/test_tutorial/test_custom_request_and_route/test_tutorial001.py;tests/test_tutorial/ | reach tests/test_dependency_class.py=none
- fastapi_14459: edited fastapi/dependencies/models.py;fastapi.dependencies.models.Dependant;fastapi.dep | targets tests/test_security_oauth2_authorization_code_bearer_scopes_openapi.py | gate tests/test_multipart_installation.py;tests/test_get_model_definitions_formfeed_escape.py;t | reach tests/test_security_oauth2_authorization_code_bearer_scopes_openapi.py=none
- fastapi_14448: edited fastapi.dependencies.models.SecurityRequirement;fastapi.dependencies.models.Depe | targets tests/test_dependency_wrapped.py | gate tests/test_multipart_installation.py | reach tests/test_dependency_wrapped.py=none
