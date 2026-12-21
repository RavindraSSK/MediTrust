export function getPasswordValidation(password) {
  return {
    minLength: Array.from(password).length >= 8,
    maxLength: Array.from(password).length <= 64 && new TextEncoder().encode(password).length <= 72,
    hasUpper: /[A-Z]/.test(password),
    hasLower: /[a-z]/.test(password),
    hasNumber: /\d/.test(password),
    hasSpecial: /[^A-Za-z0-9]/.test(password),
  };
}

export const PASSWORD_RULE_ITEMS = [
  ["minLength", "Minimum 8 characters"],
  ["maxLength", "Maximum 64 characters and 72 UTF-8 bytes"],
  ["hasUpper", "At least one uppercase letter"],
  ["hasLower", "At least one lowercase letter"],
  ["hasNumber", "At least one number"],
  ["hasSpecial", "At least one special character"],
];

export function isPasswordValid(password) {
  return Object.values(getPasswordValidation(password)).every(Boolean);
}

export function getPasswordValidationMessage(password) {
  const rules = getPasswordValidation(password);
  if (!rules.minLength || !rules.maxLength) return "Password must be 8 to 64 characters long and fit within 72 UTF-8 bytes.";
  if (!rules.hasUpper) return "Password must include at least one uppercase letter.";
  if (!rules.hasLower) return "Password must include at least one lowercase letter.";
  if (!rules.hasNumber) return "Password must include at least one number.";
  if (!rules.hasSpecial) return "Password must include at least one special character.";
  return "";
}

