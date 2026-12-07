const fields = ["amount", "date", "vendor", "category", "description", "account"];

export default function ImportOptions({ settings, onChange, disabled }) {
  const mapping = JSON.parse(settings.column_mapping || "{}");
  function setColumn(field, value) {
    if (value.trim()) mapping[field] = value;
    else delete mapping[field];
    onChange({ ...settings, column_mapping: JSON.stringify(mapping) });
  }

  return (
    <details className="panel import-options">
      <summary>CSV import options</summary>
      <fieldset className="analytics-fields" disabled={disabled}>
        <legend>Column mapping</legend>
        {fields.map((field) => (
          <label key={field}>
            {field[0].toUpperCase() + field.slice(1)} column
            <input value={mapping[field] || ""} placeholder="Auto-detect" onChange={(event) => setColumn(field, event.target.value)} />
          </label>
        ))}
      </fieldset>
      <fieldset className="analytics-fields" disabled={disabled}>
        <legend>Ledger formats</legend>
        <label>
          Number format
          <select value={settings.number_format || "decimal_point"}
            onChange={(event) => onChange({ ...settings, number_format: event.target.value })}>
            <option value="decimal_point">1,234.56</option>
            <option value="decimal_comma">1.234,56</option>
          </select>
        </label>
        <label>
          Ambiguous date order
          <select value={settings.day_first || "false"}
            onChange={(event) => onChange({ ...settings, day_first: event.target.value })}>
            <option value="false">Month first</option>
            <option value="true">Day first</option>
          </select>
        </label>
        <label>
          Expenditure sign
          <select value={settings.expense_sign || "positive"}
            onChange={(event) => onChange({ ...settings, expense_sign: event.target.value })}>
            <option value="positive">Positive amounts</option>
            <option value="negative">Negative amounts</option>
          </select>
        </label>
      </fieldset>
    </details>
  );
}
