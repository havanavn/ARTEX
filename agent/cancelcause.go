package agent

import (
	"context"
	"errors"
	"fmt"
)

// AbortCause names why an agent run's context was cancelled. Every cancellation
// site should attach one so the activity trace can report the real initiator.
type AbortCause struct {
	Code  string
	Short string
	Text  string
}

func (c *AbortCause) Error() string { return c.Text }

func cause(code, short, text string) *AbortCause {
	return &AbortCause{Code: code, Short: short, Text: text}
}

// Causef builds a cause that includes runtime-specific detail.
func Causef(code, short, format string, args ...any) *AbortCause {
	return &AbortCause{Code: code, Short: short, Text: fmt.Sprintf(format, args...)}
}

var (
	// Task-level execution context.
	AbortPausedByUser = cause("paused_by_user", "The user paused the task",
		"The user paused the task via the task control API (POST /api/tasks/{id}/control, action=pause). This Planner/Worker run was actively cancelled; the in-flight intent is returned to frontier(open), and once the task resumes it is claimed again and executed from the beginning")
	AbortPausedByOrchestrator = cause("paused_by_orchestrator", "The orchestration Agent paused the task",
		"The orchestration Agent called the pause_task tool to pause this task. This Planner/Worker run was actively cancelled; the running intent is returned to frontier(open) and will be re-executed after resuming")
	AbortTaskDeleted = cause("task_deleted", "Task deleted",
		"The task is being deleted (DELETE /api/tasks/{id}); the delete barrier has cancelled the task's running Planner, Worker and main Agent; the results of this run will no longer be used")
	AbortPausedOnReload = cause("paused_on_reload", "The backend restored the task's paused state",
		"On startup the backend restored the task's paused state from the state persisted in the database. This run was cancelled; normally no Agent is running during the restore phase")
	AbortGoalMet = cause("goal_met", "The planner determined that the task goal has been achieved",
		"The planner determined that the task goal has been achieved and set the task to done, then cancelled the Workers still running; these intents are marked stopped, not failed")
	AbortSettleDrainTimeout = cause("settle_drain_timeout", "The wait time for task timeout wrap-up has been exhausted",
		"After the task hit its timeout it waited for running Workers to wind down gracefully, but the 90-second drain grace period was still not enough, so a hard cancel was performed; intents are marked exhausted, and facts and assets already written during the wind-down phase are retained")

	// Per-work context.
	AbortKilledByPlanner = cause("killed_by_planner", "The planner terminated this intent",
		"The planner called kill_work to deliberately terminate this intent, which usually means the direction went off track or there is no further value in continuing; the intent is marked stopped and will not be re-claimed automatically")
	AbortWorkPausedByUser = cause("work_paused_by_user", "The user paused this Worker intent",
		"The user paused the running Worker. This call was cancelled and the intent moved to paused; all intents, facts, findings and activity records already registered are kept, and after resuming it re-executes from the beginning")
	AbortWorkCancelledByUser = cause("work_cancelled_by_user", "The user deleted this Worker intent",
		"The user deleted the running Worker. This call was cancelled; after the Worker exits the write region, the server handles this intent according to the deletion mode the user chose — a soft delete only marks it as deleted and keeps all output, a hard delete cascades and removes this intent together with the downstream nodes supported only by it")
	AbortWorkFinished = cause("work_finished", "Worker finished normally and released its context",
		"Worker finished normally; the engine released its context resources in detachWork. This is not a run interruption; if it appears in an interruption message, the cancellation and the wrap-up event raced each other")
	AbortPausedRaceGuard = cause("paused_race_guard", "Refused to start a new run while the task is paused",
		"While the task is paused the engine refuses to issue new execution contexts, preventing a race between claim and pause from letting Workers keep starting; intents already claimed are returned to the frontier")

	// Main Agent and standalone conversation contexts.
	AbortChatStoppedByUser = cause("chat_stopped_by_user", "The user stopped this conversation turn",
		"The user clicked stop, actively aborting this round of the main Agent or session Agent run. Activity records already produced are kept, and the next message can still be sent")
	AbortChatPausedWithTask = cause("chat_paused_with_task", "The task was paused, aborting the main Agent conversation",
		"When the user paused the task, the running main Agent conversation was cancelled along with it. Activity records already produced are kept; after the task resumes, this turn's message is not replayed automatically")
	AbortChatTurnFinished = cause("chat_turn_finished", "This conversation round has ended normally and its context has been released",
		"This conversation round has ended normally, and the server is releasing the context resources of this round. This is not a run interruption; if it shows up in an interruption message, the cancellation and the wrap-up event raced each other")

	// Process-level and per-run hard backstop.
	AbortShutdown = cause("shutdown", "The backend process is shutting down",
		"The backend process received SIGINT or SIGTERM and is restarting, updating or shutting down. All running Agents will be cancelled; after the restart, leftover running intents are reset to open and executed again")
	AbortRunHardTimeout = cause("run_hard_timeout", "The hard-timeout fallback for a single run has been triggered",
		"A single run exceeded the soft wall-clock budget plus the extra grace period, which means a model request or some tool failed to return for a long time, so the normal turn-boundary wrap-up could not run. Focus on inspecting the last tool call that had not returned before the interruption")
)

// AbortReason resolves the named cause attached to a cancelled run context.
func AbortReason(ctx context.Context) (code, short, text string, ok bool) {
	c := context.Cause(ctx)
	if c == nil {
		return "", "", "", false
	}
	var ac *AbortCause
	if errors.As(c, &ac) {
		return ac.Code, ac.Short, ac.Text, true
	}
	switch {
	case errors.Is(c, context.DeadlineExceeded):
		return "deadline_exceeded", "The upstream context reached its deadline",
			"The upstream context reached its deadline, but the setter did not attach a named cause via WithTimeoutCause: " + c.Error(), true
	case errors.Is(c, context.Canceled):
		return "canceled_no_cause", "The canceller attached no named reason",
			"The upstream context was cancelled, but the canceller did not attach a named cause via context.WithCancelCause; register the cause in agent/cancelcause.go and wire it into that cancellation point", true
	default:
		return "other", firstLine(c.Error(), 80), c.Error(), true
	}
}
