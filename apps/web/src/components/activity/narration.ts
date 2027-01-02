import { budget, elapsedSeconds, verifiedCount, type RunState } from "@/lib/reducer";
import { formatSeconds } from "@/lib/cn";

/** What the agent is doing right now, in words a person would use (PRD §4.8). */
export function narrate(state: RunState): { title: string; detail: string } {
  const running = state.questions.filter((q) => q.status === "running").length;
  switch (state.status) {
    case "idle":
    case "queued":
      return { title: "Waiting to start", detail: "The run is in the queue." };
    case "awaiting_review":
      return { title: "Waiting for your review", detail: "Approve or edit the plan before any searching starts." };
    case "completed": {
      const b = budget(state);
      return {
        title: `Done in ${formatSeconds(elapsedSeconds(state))}`,
        detail: `${verifiedCount(state)} quotes verified against their pages · ${state.report.citations ?? 0} citations, all checked in code · ${b.searches.used} searches, ${b.pages.used} pages`,
      };
    }
    case "failed":
      return { title: "The run stopped", detail: state.errors.at(-1)?.message ?? "Something went wrong." };
    case "cancelled":
      return { title: "Cancelled", detail: "Stopped at the last finished step." };
  }
  switch (state.stage) {
    case "plan":
      return { title: "Planning", detail: "Splitting the objective into smaller research questions." };
    case "research":
      return {
        title: state.round > 0 ? `Follow-up round ${state.round}` : "Researching in parallel",
        detail: `${running || state.questions.length} agent${running === 1 ? "" : "s"} searching the web and reading pages, each on its own question.`,
      };
    case "assess":
      return { title: "Checking coverage", detail: "Is there enough verified evidence for every question? If not, one more bounded round." };
    case "write":
      return { title: "Writing the report", detail: "From verified evidence only, citing each claim." };
    case "verify":
      return { title: "Checking every citation", detail: "Each citation must point to a quote that was found on its page." };
    default:
      return { title: "Starting", detail: "" };
  }
}
