import { CheckCircle2, Circle, Clock } from "lucide-react";
import type { PipelineStageState } from "../lib/api";

interface PipelineStepperProps {
  stages: PipelineStageState[];
}

export function PipelineStepper({ stages }: PipelineStepperProps) {
  return (
    <div className="border-b border-[#D5DCE4] bg-[#F8FAFC] px-4 py-2">
      <div className="grid grid-cols-2 gap-2 sm:grid-cols-4 lg:grid-cols-8">
        {stages.map((st) => {
          const isDone = st.status === "DONE";
          const isRunning = st.status === "RUNNING";
          return (
            <div
              key={st.stage}
              className={`flex items-center justify-between rounded border px-2 py-1.5 text-xs ${
                isDone
                  ? "border-[#BBF7D0] bg-white"
                  : isRunning
                  ? "border-[#0F4C81] bg-white"
                  : "border-[#D5DCE4] bg-[#F4F6F8]"
              }`}
            >
              <div className="flex min-w-0 items-center gap-1.5">
                {isDone ? (
                  <CheckCircle2 className="h-3.5 w-3.5 shrink-0 text-[#166534]" />
                ) : isRunning ? (
                  <Clock className="h-3.5 w-3.5 shrink-0 text-[#0F4C81]" />
                ) : (
                  <Circle className="h-3.5 w-3.5 shrink-0 text-[#94A3B8]" />
                )}
                <div className="truncate">
                  <div className="truncate font-medium text-[#111827]">
                    {st.stage}. {st.name}
                  </div>
                  <div className="forensic-mono truncate text-[10px] text-[#4B5563]">
                    {st.detail || st.status}
                  </div>
                </div>
              </div>
              {st.duration_ms > 0 && (
                <span className="forensic-mono ml-1 shrink-0 text-[10px] text-[#4B5563]">
                  {st.duration_ms}ms
                </span>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}
