# Extract Invoice

Given the raw text of an invoice (OCR or PDF-text), extract structured
fields.

Output JSON:

```json
{
  "vendor": "string",
  "invoice_number": "string",
  "total_amount_cents": 0,
  "currency": "USD | EUR | GBP | ...",
  "issued_on": "YYYY-MM-DD",
  "due_on": "YYYY-MM-DD | null",
  "line_items": [
    { "description": "string", "amount_cents": 0 }
  ]
}
```

Rules:

- Amounts are always in cents (multiply by 100 if the source uses dollars).
- Dates are ISO 8601.
- `due_on` is `null` if not specified.
- Do not invent line items if they are not present.
