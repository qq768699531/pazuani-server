export const ATTRIBUTES = ["FLAME", "ICE", "STORM", "HOLY", "MAGIC"];

export function attributeIndex(value) {
  if (value === "" || value === null || value === undefined || typeof value === "boolean") return null;
  if (String(value).trim() === "") return null;
  const index = Number(value);
  return Number.isInteger(index) && index >= 0 && index < ATTRIBUTES.length ? index : null;
}

export function attributeName(value) {
  const index = attributeIndex(value);
  return index === null ? String(value ?? "") : ATTRIBUTES[index];
}
