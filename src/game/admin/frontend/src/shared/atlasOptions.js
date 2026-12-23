const collator = new Intl.Collator("ja", {numeric: true, sensitivity: "base"});

export function arrange(rows, fields, options) {
  const value = (row, key) => fields[key].get ? fields[key].get(row) : row[key];
  const filters = [];
  for (const key of Object.keys(fields)) {
    if (options[key] != null) filters.push(row => {
      const actual = value(row, key);
      return Array.isArray(actual) ? actual.some(item => String(item) === options[key]) : String(actual) === options[key];
    });
    const low = options[key + "_min"], high = options[key + "_max"];
    if (low == null && high == null) continue;
    const min = Number(low ?? -Infinity), max = Number(high ?? Infinity);
    filters.push(row => {
      const n = value(row, key);
      return n != null && n !== "" && n >= min && n <= max;
    });
  }
  const result = rows.filter(row => filters.every(matches => matches(row)));
  if (options.sort) {
    const key = options.sort;
    result.sort((a, b) => {
      const left = value(a, key), right = value(b, key);
      const order = typeof left === "number" && typeof right === "number"
        ? left - right : collator.compare(left ?? "", right ?? "");
      return options.desc ? -order : order;
    });
  }
  return result;
}

export function querySuffix({search, ...options}) {
  const query = new URLSearchParams(options).toString();
  return query ? "&" + query : "";
}
