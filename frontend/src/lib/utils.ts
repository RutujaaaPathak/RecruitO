import { clsx, type ClassValue } from "clsx"
import { twMerge } from "tailwind-merge"

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs))
}

/** Up to two initials. Signs such as brackets are ignored, so "Anushka (Test)" gives "AT". */
export const initialsOf = (name: string | null | undefined): string =>
  (name ?? "").split(/[^\p{L}\p{M}\p{N}]+/u).filter(Boolean).slice(0, 2).map(word => [...word][0]).join("").toUpperCase() || "U";
