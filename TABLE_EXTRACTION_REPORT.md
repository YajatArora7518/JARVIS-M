# Table Extraction Report

The existing bounded HTML table extractor was retained and reused. It
supports headers, rows, captions, bounded table/row/column counts, and
standings classification with rank, entity, and points column indexes.

The existing Stage 3 tests verify ranking-shaped tables, preserved cells,
and source-page metadata. Dynamic browser-table loading, pagination, sorting,
and live scoreboard extraction remain **NOT VERIFIED** because CDP was
inactive. Missing values are preserved rather than inferred.
