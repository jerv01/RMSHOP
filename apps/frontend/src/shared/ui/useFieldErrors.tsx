import { useId, useState } from "react";
import { ApiError } from "@/shared/api/client";

export type FormErrors = Partial<Record<string, string>>;

/** Only validation responses may supply field messages. Never render server internals. */
export function apiFieldErrors(error: unknown): FormErrors {
  return error instanceof ApiError && error.status >= 400 && error.status < 500
    ? Object.fromEntries(
        Object.entries(error.fields).map(([key, messages]) => [key, messages.join(" ")]),
      )
    : {};
}

export function useFieldErrors() {
  const id = useId();
  const [errors, setErrors] = useState<FormErrors>({});
  function clearError(name: string) {
    setErrors((current) => ({ ...current, [name]: undefined }));
  }
  function accessibility(name: string) {
    return {
      "aria-invalid": Boolean(errors[name]),
      "aria-describedby": errors[name] ? `${id}-${name}-error` : undefined,
    };
  }
  function fieldError(name: string) {
    return errors[name] ? (
      <span id={`${id}-${name}-error`} role="alert" className="field-error">
        {errors[name]}
      </span>
    ) : null;
  }
  return { errors, setErrors, clearError, accessibility, fieldError };
}
