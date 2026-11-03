tasks scored: 129; checkout errors: 0 []

**Table 2. Edit-set prediction, all tasks** (n = 129)

| Method | Recall@3 | Recall@8 | Full coverage@8 | Ripple recall@8 |
|---|---|---|---|---|
| Keyword search (Ember's grep) | 41.3 | 68.4 | 60.2 | 39.6 (n=37) |
| File BM25 | 36.9 | 52.6 | 46.9 | 32.7 (n=37) |
| Blast Radius | 43.7 | 54.4 | 45.3 | 23.6 (n=37) |
| - no twin edges | 43.7 | 54.4 | 45.3 | 23.6 (n=37) |
| - no docs edges | 43.8 | 55.2 | 46.1 | 26.3 (n=37) |
| - no call edges | 40.4 | 51.8 | 43.8 | 21.8 (n=37) |
| - no async recovery | 42.5 | 58.0 | 49.2 | 22.1 (n=37) |

**Table 3. Rippling tasks only (more than one gold file)** (n = 38)

| Method | Recall@3 | Recall@8 | Full coverage@8 | Ripple recall@8 |
|---|---|---|---|---|
| Keyword search (Ember's grep) | 36.4 | 56.8 | 28.9 | 39.6 (n=37) |
| File BM25 | 24.2 | 40.2 | 21.1 | 32.7 (n=37) |
| Blast Radius | 26.1 | 41.2 | 10.5 | 23.6 (n=37) |
| - no twin edges | 26.1 | 41.2 | 10.5 | 23.6 (n=37) |
| - no docs edges | 26.4 | 44.0 | 13.2 | 26.3 (n=37) |
| - no call edges | 20.3 | 37.5 | 10.5 | 21.8 (n=37) |
| - no async recovery | 24.8 | 40.2 | 10.5 | 22.1 (n=37) |

**Single-file tasks only** (n = 91)

| Method | Recall@3 | Recall@8 | Full coverage@8 | Ripple recall@8 |
|---|---|---|---|---|
| Keyword search (Ember's grep) | 43.3 | 73.3 | 73.3 | - |
| File BM25 | 42.2 | 57.8 | 57.8 | - |
| Blast Radius | 51.1 | 60.0 | 60.0 | - |
| - no twin edges | 51.1 | 60.0 | 60.0 | - |
| - no docs edges | 51.1 | 60.0 | 60.0 | - |
| - no call edges | 48.9 | 57.8 | 57.8 | - |
| - no async recovery | 50.0 | 65.6 | 65.6 | - |

**The 25 hand-read tasks** (n = 25)

| Method | Recall@3 | Recall@8 | Full coverage@8 | Ripple recall@8 |
|---|---|---|---|---|
| Keyword search (Ember's grep) | 48.8 | 63.4 | 58.3 | 43.8 (n=6) |
| File BM25 | 47.9 | 61.9 | 54.2 | 43.1 (n=6) |
| Blast Radius | 48.3 | 60.7 | 50.0 | 47.2 (n=6) |
| - no twin edges | 48.3 | 60.7 | 50.0 | 47.2 (n=6) |
| - no docs edges | 48.3 | 60.7 | 50.0 | 47.2 (n=6) |
| - no call edges | 48.3 | 51.0 | 41.7 | 38.9 (n=6) |
| - no async recovery | 48.3 | 58.8 | 50.0 | 36.1 (n=6) |

**Full coverage@8 by ripple kind** (Blast Radius / BM25 / keyword, percent)

| Kind | n | Blast Radius | File BM25 | Keyword |
|---|---|---|---|---|
| single file | 88 | 62 | 57 | 76 |
| second file in same package | 21 | 14 | 33 | 33 |
| library + docs_src example | 12 | 8 | 8 | 25 |
| many files (5+) | 4 | 0 | 0 | 0 |
| single file (docs_src only) | 3 | 0 | 67 | 0 |
| twin package | 1 | 0 | 0 | 100 |

No-seed tasks: 18 ['fastapi_11355', 'fastapi_14077', 'fastapi_14430', 'fastapi_14482', 'fastapi_14485', 'fastapi_15280', 'requests_6757', 'requests_7427', 'rich_3063', 'rich_3105', 'rich_3468', 'rich_3469', 'rich_3472', 'rich_3675', 'rich_3676', 'rich_3944', 'rich_4075', 'rich_4076']
Tasks whose fix creates files: 11 (gold files created: 49, of which docs_src: 21)
docs_src tasks: 15; docs_src gold files: 34, created by the fix: 21, existing at base: 13
Tasks with no gold file at base (all new): ['fastapi_15661']
build_s: median 5.015, max 35.921
walk_s: median 0.005, max 0.233
seconds_total: median 7.950, max 46.270
  build_s fastapi: median 7.81
  build_s requests: median 0.71
  build_s rich: median 2.44
  build_s httpx: median 0.34

Tasks where full@8 differs between Blast Radius and BM25:
  fastapi_12942 (single file, gold 1): blast 0.0 bm25 1.0 keyword 1.0
  fastapi_14099 (library + docs_src example, gold 2): blast 1.0 bm25 0.0 keyword 1.0
  fastapi_14258 (single file, gold 1): blast 0.0 bm25 1.0 keyword 1.0
  fastapi_14297 (single file, gold 1): blast 1.0 bm25 0.0 keyword 1.0
  fastapi_14303 (single file, gold 1): blast 0.0 bm25 1.0 keyword 1.0
  fastapi_14349 (single file, gold 1): blast 0.0 bm25 1.0 keyword 1.0
  fastapi_14361 (single file, gold 1): blast 0.0 bm25 1.0 keyword 1.0
  fastapi_14455 (single file, gold 1): blast 1.0 bm25 0.0 keyword 1.0
  fastapi_14463 (single file, gold 1): blast 0.0 bm25 1.0 keyword 1.0
  fastapi_14492 (single file (docs_src only), gold 1): blast 0.0 bm25 1.0 keyword 0.0
  fastapi_14512 (single file, gold 1): blast 1.0 bm25 0.0 keyword 1.0
  fastapi_14786 (single file, gold 1): blast 1.0 bm25 0.0 keyword 0.0
  fastapi_14986 (second file in same package, gold 2): blast 0.0 bm25 1.0 keyword 0.0
  fastapi_15023 (single file (docs_src only), gold 1): blast 0.0 bm25 1.0 keyword 0.0
  fastapi_15588 (single file, gold 1): blast 0.0 bm25 1.0 keyword 0.0
  fastapi_15763 (single file, gold 1): blast 0.0 bm25 1.0 keyword 1.0
  fastapi_15800 (library + docs_src example, gold 2): blast 0.0 bm25 1.0 keyword 1.0
  fastapi_9555 (single file, gold 1): blast 1.0 bm25 0.0 keyword 1.0
  requests_6757 (second file in same package, gold 2): blast 0.0 bm25 1.0 keyword 0.0
  requests_7427 (single file, gold 1): blast 0.0 bm25 1.0 keyword 1.0
  rich_2943 (single file, gold 1): blast 1.0 bm25 0.0 keyword 1.0
  rich_3006 (single file, gold 1): blast 1.0 bm25 0.0 keyword 0.0
  rich_3064 (single file, gold 1): blast 1.0 bm25 0.0 keyword 1.0
  rich_3471 (single file, gold 1): blast 1.0 bm25 0.0 keyword 1.0
  rich_3472 (single file, gold 1): blast 0.0 bm25 1.0 keyword 1.0
  rich_3480 (single file, gold 1): blast 1.0 bm25 0.0 keyword 1.0
  rich_3535 (second file in same package, gold 2): blast 0.0 bm25 1.0 keyword 1.0
  rich_3718 (single file, gold 1): blast 1.0 bm25 0.0 keyword 0.0
  rich_3772 (single file, gold 1): blast 1.0 bm25 0.0 keyword 0.0
  rich_3777 (second file in same package, gold 2): blast 0.0 bm25 1.0 keyword 0.0
  rich_3935 (single file, gold 1): blast 1.0 bm25 0.0 keyword 0.0
  rich_4077 (single file, gold 1): blast 1.0 bm25 0.0 keyword 0.0

Rippling tasks Ember was given (12) and whether each method covers them fully:
  fastapi_14962 gold 3(+0 new): blast r8 0.6667 full 0.0 | bm25 r8 0.6667 | kw r8 0.6667
  fastapi_14978 gold 2(+1 new): blast r8 0.0 full 0.0 | bm25 r8 0.0 | kw r8 1.0
  fastapi_14986 gold 2(+0 new): blast r8 0.0 full 0.0 | bm25 r8 1.0 | kw r8 0.5
  fastapi_15030 gold 3(+6 new): blast r8 0.0 full 0.0 | bm25 r8 0.0 | kw r8 0.3333
  fastapi_15280 gold 1(+1 new): blast r8 0.0 full 0.0 | bm25 r8 0.0 | kw r8 0.0
  httpx_3672 gold 7(+0 new): blast r8 0.8571 full 0.0 | bm25 r8 0.8571 | kw r8 1.0
  requests_6757 gold 2(+0 new): blast r8 0.0 full 0.0 | bm25 r8 1.0 | kw r8 0.5
  requests_7505 gold 2(+0 new): blast r8 1.0 full 1.0 | bm25 r8 1.0 | kw r8 1.0
  rich_3934 gold 2(+0 new): blast r8 0.5 full 0.0 | bm25 r8 0.0 | kw r8 0.0
  rich_3938 gold 2(+0 new): blast r8 0.5 full 0.0 | bm25 r8 0.0 | kw r8 0.5
  rich_3942 gold 2(+0 new): blast r8 1.0 full 1.0 | bm25 r8 1.0 | kw r8 1.0
  rich_4070 gold 9(+0 new): blast r8 0.5556 full 0.0 | bm25 r8 0.3333 | kw r8 0.2222
