# TACO source

`taco-4a.xlsx` is the official *Tabela Brasileira de Composição de Alimentos*
(TACO), 4th edition, published by NEPA/UNICAMP.

- Source: <https://www.nepa.unicamp.br/wp-content/uploads/sites/27/2023/10/Taco-4a-Edicao.xlsx>
- Retrieved: 2026-07-16
- SHA-256: `a66b8ec528daeabc63bc2b015fc9bd8c6d76b941c2fc0ed93a4311d449302d14`
- Workbook rows: 597 foods
- Locally usable rows: 582 foods with calories, protein, carbohydrates, and fat

The application rounds values to the precision displayed by the workbook,
represents the workbook's `Tr` (trace) marker as zero, and skips rows containing
unavailable (`NA`), unpublished (`*`), or blank required macro values. It never
estimates missing nutrition values.
