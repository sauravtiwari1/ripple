# Design and frontend audit

## Direction

The interface uses charcoal (`#20251F`), vivid gold (`#F0D232`), warm off-white (`#F5F6F0`), and electric lime (`#D4F765`). Gold anchors primary actions; lime emphasizes walkthrough progress and fresh handover. Status colors preserve a separate meaning: green scope checks, amber correction, blue unknown, and violet source conflict. Text labels accompany every status.

Typography uses a local system font stack with no network font dependency. Strong event titles, tabular monetary figures, readable input values, and consistent spacing create a clear hierarchy. The visual refresh keeps all original backend operations connected.

## Audit changes

| Original issue | Change |
|---|---|
| Tiny, pale supporting text and uneven hierarchy | Larger controls and body copy, stronger color contrast, explicit semantic colors, and a shared visual vocabulary |
| Full graph shrank every node and dragged nodes reverted | Default key-check view, separate full/attention/task views, controlled node state, preserved drag positions, stable fit behavior, and keyboard activation |
| Long panes made the presentation depend on scrolling | Bounded desktop intake/action panes, a separate confirmation footer, and a one-screen Focus view |
| Mobile layout and dense desktop controls competed for width | Stacked phone layout, intermediate tablet grid, compact telemetry, responsive navigation and safe horizontal scrolling inside the task table |
| Loading replaced the product with a generic spinner | Workspace-shaped skeleton, inline operation status, and a privacy curtain during identity changes |
| Custom dialogs did not consistently contain keyboard focus | Native modal dialogs, explicit Tab wrap, Escape handling, background inertness, focus restoration, and modal-local error messages |
| Role changes briefly requested the previous organization’s event | Authenticate, load the permitted event list and event, then atomically replace the workspace and clear prior scoped query data |
| Reset required the treasurer perspective and reloaded the page | Explicit development-only restart authenticates as Maya, resets through the guarded endpoint, obtains a fresh session, and rehydrates the real workspace without navigation |
| Connection loss could replace the workspace or leave edits unclear | Keep the last in-memory results visibly read-only; block changes and verify identity on reconnection |

The five-beat walkthrough is product guidance, not a substitute policy/workflow engine. Its controls call existing authenticated APIs and display their returned state. They never fabricate a completion, permission, source finding, or runtime figure. The review beat explicitly uses Jordan’s seeded advisor session, while the replay beat uses Alex’s incoming-officer session.

## Verification scope

Playwright checks the desktop workspace, a 390px phone, intermediate 768px/1024px widths, graph dragging, dialog autofocus, backward Tab containment, Escape and focus restoration, five-beat replay/reset, and disconnected-backend recovery. Axe audits target WCAG 2 A/AA and 2.1 AA tags on the workspace, simulator, playbook, activity view, policy source, email draft, and task evidence dialog. Automated checks are not a complete accessibility certification or a replacement for assistive-technology user testing.

The graph preserves React Flow attribution and improves the attribution link’s contrast. Reduced-motion preferences disable decorative transitions and graph fit animation. No private event data is written to localStorage or a service worker; the selected event ID is the only persisted browser workspace preference.
