import { CheckCircle2, HelpCircle } from "lucide-react";

const OPTION_LETTERS = ["A", "B", "C", "D", "E", "F"];

interface McqQuestionCardProps {
  questionText: string;
  options: string[];
  selectedOption?: number;
  categoryLabel?: string;
  badges?: Array<string | null | undefined>;
  disabled?: boolean;
  onSelect(option: number): void;
}

export default function McqQuestionCard({
  questionText,
  options,
  selectedOption,
  categoryLabel,
  badges = [],
  disabled = false,
  onSelect,
}: McqQuestionCardProps): JSX.Element {
  return (
    <div className="p-6 rounded-xl bg-surface border border-line">
      {(categoryLabel || badges.length > 0) && (
        <div className="flex flex-wrap items-center gap-2 mb-4">
          {categoryLabel && (
            <span className="text-xs px-2.5 py-1 rounded-full bg-brand-tint text-brand-ink">
              {categoryLabel}
            </span>
          )}
          {badges.map(
            (badge, index) =>
              badge && (
                <span
                  key={`${badge}-${index}`}
                  className="text-xs px-2.5 py-1 rounded-full bg-warn-tint text-warn"
                >
                  {badge}
                </span>
              )
          )}
        </div>
      )}

      <h2 className="text-lg leading-relaxed font-medium flex gap-3">
        <HelpCircle size={22} className="text-brand-ink shrink-0 mt-1" />
        <span>{questionText}</span>
      </h2>

      <div className="mt-6 space-y-3">
        {options.map((option, optionIndex) => {
          const isSelected = selectedOption === optionIndex;
          return (
            <button
              key={optionIndex}
              type="button"
              onClick={() => onSelect(optionIndex)}
              disabled={disabled}
              className={`w-full text-left p-4 rounded-lg border transition flex items-start gap-3 ${
                isSelected
                  ? "bg-brand-tint border-brand/30"
                  : "bg-surface border-line hover:bg-sunken"
              }`}
            >
              <span
                className={`shrink-0 w-7 h-7 rounded-full flex items-center justify-center text-xs font-semibold border ${
                  isSelected
                    ? "bg-brand text-on-brand border-brand"
                    : "border-line-strong text-faint"
                }`}
              >
                {OPTION_LETTERS[optionIndex]}
              </span>
              <span className="text-ink leading-relaxed">{option}</span>
              {isSelected && (
                <CheckCircle2
                  size={18}
                  className="ml-auto shrink-0 text-brand-ink mt-0.5"
                />
              )}
            </button>
          );
        })}
      </div>

      <p className="mt-4 text-xs text-faint">
        {selectedOption !== undefined
          ? `Selected ${OPTION_LETTERS[selectedOption]} — you can change your answer before submitting`
          : "Correct answers are never shown during the test."}
      </p>
    </div>
  );
}
