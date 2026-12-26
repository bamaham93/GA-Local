# Projects and tasks: first increment

Open **Web Tools → Projects & Tasks** (`/todo/`). Cash Drawer Audit remains at
`/todo/cash-audit/` with its existing model and workflow.

Each active store has its own projects and task list. A project has a free-text
category. Tasks can stand alone or belong to a project, with one level of
subtasks, an assignee, priority, status, customer ID, description, next action,
waiting-on name, due date and follow-up date. All store members can collaborate
on that store's tasks and add notes; edits record an actor and field history.
Staff, Admin and Management flags do not bypass store membership. Superusers
can access all active stores. Assignees must be active users with access to the
selected store. The existing canonical store helper also recognizes legacy
location groups. There are no task delete endpoints or background side effects.

## Follow-up behavior

- Follow-up due includes all unresolved tasks whose follow-up date is today or
  earlier, including waiting tasks. Dates use the request's existing local-time
  middleware. Dates never auto-complete tasks.
- Needs next action shows unresolved tasks with an empty next action, plus
  waiting tasks without a follow-up date. Waiting without a date is allowed
  deliberately, so imported or incomplete work remains visible.
- Other queues cover overdue, due today, all waiting, follow-ups in the next
  seven days, all open and closed. Counts cover the selected store; project,
  assignment and text filters refine the list. Lists paginate at 40 tasks.
- Parents cannot be marked done with unresolved subtasks. Reopen a closed
  parent before adding or reopening unresolved child work.

## Migration and rollout

`todo.0002` adds Project, Task and TaskEvent tables, one queue index and source
identity constraints. It does not alter or backfill CashAudit. Apply with the
normal Django migration process. Tests build the schema in an isolated test DB;
never migrate a production DB to smoke-test this feature.

Before production promotion, AGENTS.md requires deployment and a changed-UI
smoke check on the Windows dev instance at
`C:\Users\Jacob\Documents\GA-Local-dev`. This feature must not be merged or
deployed without separate authorization. Linux tests do not replace that gate.

## Next increments

1. Recurring task templates with an explicit timezone, stable occurrence keys,
   missed-run policy and idempotent generation. No recurrence worker ships here.
2. Group/team views and richer project editing, with explicit membership and
   permission policy rather than automatically broadening store access.
3. Verified task producers for shed photos, website discrepancies and order/load
   checks. The `(store, source_kind, source_key)` conditional unique constraint
   reserves a durable, namespaced source identity for idempotent upserts;
   both identity fields must be present together. These are producer-owned and
   cannot be edited in the manual form. Manual tasks leave both blank.
   Producers must validate source store ownership, run model validation, and
   create history in the same transaction. No guessed object links ship here.
   Use namespaced kind plus stable object/rule/occurrence key as needed. Future
   reconciliations must record evidence freshness and distinguish unavailable
   from resolved; never close tasks on stale or missing source data.
4. Digest/notification integration based on the same queues, with deduplication,
   user preferences and existing authorized delivery infrastructure. No email,
   notification, audit integrations or automatic completion ships here.
