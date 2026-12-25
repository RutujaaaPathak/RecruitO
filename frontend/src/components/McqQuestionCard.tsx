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
    <div className="p-6 rounded-2xl bg-white/5 border border-white/10">
      {(categoryLabel || badges.length > 0) && (
        <div className="flex flex-wrap items-center gap-2 mb-4">
          {categoryLabel && (
            <span className="text-[11px] uppercase tracking-wider px-2.5 py-1 rounded-full bg-violet-500/20 text-violet-300">
              {categoryLabel}
            </span>
          )}
          {badges.map(
            (badge, index) =>
              badge && (
                <span
                  key={`${badge}-${index}`}
                  className="text-[11px] uppercase tracking-wider px-2.5 py-1 rounded-full bg-yellow-500/15 text-yellow-300"
                >
                  {badge}
                </span>
              )
          )}
        </div>
      )}

      <h2 className="text-xl leading-relaxed font-medium flex gap-3">
        <HelpCircle size={22} className="text-violet-400 shrink-0 mt-1" />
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
              className={`w-full text-left p-4 rounded-xl border transition flex items-start gap-3 ${
                isSelected
                  ? "bg-violet-500/15 border-violet-500/40"
                  : "bg-white/5 border-white/10 hover:bg-white/10"
              }`}
            >
              <span
                className={`shrink-0 w-7 h-7 rounded-full flex items-center justify-center text-xs font-semibold border ${
                  isSelected
                    ? "bg-violet-500 text-white border-violet-400"
                    : "border-white/20 text-white/50"
                }`}
              >
                {OPTION_LETTERS[optionIndex]}
              </span>
              <span className="text-white/85 leading-relaxed">{option}</span>
              {isSelected && (
                <CheckCircle2
                  size={18}
                  className="ml-auto shrink-0 text-violet-400 mt-0.5"
                />
              )}
            </button>
          );
        })}
      </div>

      <p className="mt-4 text-xs text-white/35">
        {selectedOption !== undefined
          ? `Selected ${OPTION_LETTERS[selectedOption]} — you can change your answer before submitting`
          : "Correct answers are never shown during the test."}
      </p>
    </div>
  );
}
