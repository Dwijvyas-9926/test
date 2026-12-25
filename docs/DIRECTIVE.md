> Written by the owner of this project. This is what the work follows.

# JARVIS — MASTER PRODUCT VISION, ARCHITECTURE, RESEARCH, AUDIT & IMPLEMENTATION DIRECTIVE

## 1. YOUR ROLE

Act as a principal software architect, senior Windows systems engineer, AI-agent researcher, autonomous-systems engineer, product designer and quality-assurance lead.

You are responsible for transforming this project into a genuinely useful, professional-grade Windows AI engineering assistant.

Do not approach this as a beginner voice-assistant project.

Do not build another generic "Jarvis" consisting of:
- A microphone.
- Speech-to-text.
- An LLM API call.
- Text-to-speech.
- A collection of hardcoded Python functions.
- A basic GUI with a chat window and animated waveform.

That architecture is explicitly insufficient for this project.

I want a robust, responsive, context-aware autonomous engineering operating system that can understand objectives, plan work, select capabilities, execute actions across applications, inspect outcomes, recover from failures and deliver completed work.

The product must be useful in everyday engineering and research workflows, not merely impressive in demonstrations.

Your decisions must be based on actual repository inspection, current technical documentation, credible research, engineering constraints and measurable tests.

---

# 2. PRODUCT IDENTITY AND VISION

**Product name:** JARVIS

**Platform:** Windows desktop application.

**Product category:** Personal AI Engineering AgentOS.

**Interaction:** Voice + GUI + text.

**AI architecture:** Hybrid cloud + local models.

**Autonomy:** Broad autonomous execution within explicit safety and permission boundaries.

**Design direction:** Minimal, premium, professional, responsive and practical.

### Core product vision

JARVIS should behave like a highly capable engineering assistant that can operate my computer, understand my projects, research technical subjects, interact with professional engineering software, manage files and execute multi-step tasks.

It should be able to accept a high-level instruction such as:

"JARVIS, research a suitable STM32 microcontroller for my next flight controller, compare its technical specifications, check availability and pricing, prepare a component comparison, and save the research in my project folder."

It should be capable of:
1. Understanding the objective and constraints.
2. Retrieving relevant project context.
3. Researching official and reliable sources.
4. Identifying the required operations.
5. Decomposing the work into dependent tasks.
6. Assigning suitable capabilities or specialists.
7. Executing independent tasks concurrently where appropriate.
8. Tracking progress.
9. Checking the actual results.
10. Recovering from errors.
11. Saving useful outputs.
12. Presenting a concise, evidence-based completion report.

The difference between a chatbot and JARVIS must be visible in the completed work.

**The ultimate product principle: JARVIS should return finished, verified work rather than merely instructions about how I could do the work myself.**

---

# 3. RESEARCH AND COMPETITIVE BENCHMARKING

Before making architectural decisions, study the following projects and their technical documentation.

Do not copy them. Understand their strengths, limitations, design decisions and lessons.

### A. Microsoft UFO / UFO² — Windows desktop agents

https://github.com/microsoft/UFO

https://www.microsoft.com/en-us/research/publication/ufo2-the-desktop-agentos/

Study:
- HostAgent and AppAgent architecture.
- Application-specific execution.
- Windows UI Automation.
- Win32 and WinCOM integration.
- Hybrid GUI and API automation.
- Multi-application workflows.
- State management.
- Application lifecycle management.
- Knowledge retrieval.
- Speculative execution.
- Execution isolation.

Identify which ideas should be adapted for JARVIS.

### B. OpenHands — Engineering agent platform

https://github.com/OpenHands/OpenHands

https://docs.openhands.dev/

Study:
- Agent execution architecture.
- Tool registration and execution.
- Agent Server separation.
- Workspaces and execution environments.
- Multiple model providers.
- Parallel agent workflows.
- Event-driven task execution.
- Tool extensibility.
- Evaluation and testing.
- Sandboxing and security.

Determine which patterns are useful for an engineering-focused personal assistant.

### C. Open Interpreter

https://github.com/OpenInterpreter/open-interpreter

https://www.openinterpreter.com/docs/desktop/install

Study:
- Desktop control.
- Local execution.
- Workspace permissions.
- Model configuration.
- Voice interaction.
- Local-first operation.
- File and application interaction.

Identify its useful design patterns and limitations for our requirements.

### D. Perplexity Computer

https://www.perplexity.ai/hub/products/computer

Study its product-level workflow:
- Goal decomposition.
- Parallel research.
- Specialised sub-agents.
- Tool integrations.
- Persistent context.
- Asynchronous execution.
- Background tasks.
- Final deliverable generation.
- Verification and task reporting.

Understand the distinction between answering a question and completing a project.

### E. Computer-use research and benchmarks

Study:

OSWorld:
https://osworld-v1.xlang.ai/

OSWorld 2.0:
https://osworld-v2.xlang.ai/

WebArena:
https://webarena.dev/

Anthropic Computer Use:
https://platform.claude.com/docs/en/agents-and-tools/tool-use/computer-use-tool

Study:
- Real-world task completion.
- GUI grounding failures.
- Long-horizon task failures.
- Tool selection.
- State tracking.
- Verification.
- Recovery.
- Safety.
- Evaluation methodology.

Do not use benchmark numbers as marketing claims. Use them to understand why computer-use agents fail and how we can measure our own system.

### F. Engineering integrations

Fusion 360 API:
https://aps.autodesk.com/developer/overview/autodesk-fusion-api

KiCad CLI:
https://docs.kicad.org/master/en/cli/cli.html

Model Context Protocol:
https://modelcontextprotocol.io/

Study how professional applications expose their own APIs, command-line interfaces, automation interfaces and structured data.

### Research deliverable

Create:

`docs/research/COMPETITIVE_ANALYSIS.md`

Include:
- Project and technology studied.
- Architecture.
- Main capabilities.
- Strengths.
- Weaknesses and limitations.
- Lessons for JARVIS.
- Features worth adopting.
- Features that should not be copied.
- Relevant documentation and source links.
- Recommended implementation priorities.

Distinguish verified technical facts from your own architectural recommendations.

---

# 4. FIRST TASK: COMPLETE EXISTING PROJECT AUDIT

Before editing files, inspect the entire existing repository.

Do not assume the project is empty.

Do not replace working modules simply because you prefer a different architecture.

Inspect:
- Repository structure.
- Entry points.
- GUI implementation.
- Voice pipeline.
- Speech recognition.
- Text-to-speech.
- LLM integrations.
- Model selection.
- Tool execution.
- Desktop automation.
- Browser automation.
- File management.
- Configuration.
- Database and memory.
- Logging.
- Async and concurrency design.
- Dependencies.
- Tests.
- Error handling.
- Security.
- Packaging.
- Existing integrations.

Trace a complete user request through the existing system:

USER INPUT → INTENT → PLANNING → MODEL → TOOL SELECTION → EXECUTION → RESULT → VERIFICATION → RESPONSE

Identify exactly where the current implementation becomes slow, inaccurate, fragile or unnecessarily dependent on an LLM.

### Specifically investigate:

1. Does the GUI freeze while the model responds?
2. Does voice processing block other operations?
3. Is every request unnecessarily sent to a cloud model?
4. Are deterministic commands being handled by an LLM?
5. Does the assistant repeatedly reconstruct context?
6. Can the system execute independent tasks concurrently?
7. Can a task be interrupted?
8. Can tasks survive temporary model or network failures?
9. Can the assistant recover when an application changes its interface?
10. Does it verify that a requested operation actually happened?
11. Can it distinguish a successful action from a failed or partially completed action?
12. Are tools implemented as reusable, typed capabilities?
13. Can the assistant work across multiple applications?
14. Is project-specific context persistent?
15. Are sensitive operations protected?
16. Are there duplicate implementations, tightly coupled modules or unnecessary dependencies?

Produce:

`docs/audit/EXISTING_SYSTEM_AUDIT.md`

Include:
- Existing architecture.
- Current feature inventory.
- Execution flow.
- Identified defects.
- Performance bottlenecks.
- Reliability problems.
- Security concerns.
- Technical debt.
- Existing features worth preserving.
- Recommended corrections.
- Prioritised severity levels.

Do not fabricate test results. Run tests and inspect actual execution paths wherever possible.

**Approval gate:** Present the audit and proposed target architecture before performing a major architectural rewrite. You may make small, isolated fixes needed to establish a safe test environment, but do not silently replace the existing application.

---

# 5. TARGET ARCHITECTURE

Design JARVIS as a modular system with clear boundaries.

The following is a target architectural direction, not permission to create unnecessary abstraction. Adapt it to the existing codebase and justify significant deviations.

## Layer 1 — Desktop experience

The Windows GUI should provide:

- Main conversational interface.
- Voice interaction.
- Push-to-talk.
- Wake-word activation.
- Task dashboard.
- Running-task indicators.
- Task progress.
- Task history.
- Notifications.
- File and artifact previews.
- Model and provider settings.
- Connected integrations.
- Permission controls.
- Memory and project settings.
- Logs and diagnostics.

Use a responsive desktop framework such as PySide6 if it fits the current implementation.

The GUI must never wait synchronously for an LLM call, long-running file operation, browser session or external integration.

Separate presentation from execution.

## Layer 2 — Voice system

Implement a robust voice pipeline.

Expected state machine:

IDLE → LISTENING → TRANSCRIBING → UNDERSTANDING → EXECUTING → SPEAKING → IDLE

Requirements:
- Reliable microphone capture.
- Device selection.
- Wake-word activation.
- Push-to-talk fallback.
- Streaming transcription where practical.
- Natural text-to-speech.
- Low-latency acknowledgements.
- Voice interruption.
- Cancellation using commands such as "JARVIS, stop".
- Follow-up context.
- Handling of recognition errors.
- Text input fallback.
- Recovery from microphone or audio-device failure.

Investigate:
- faster-whisper.
- openWakeWord.
- Piper.
- Cloud TTS providers.

Benchmark alternatives before selecting the final stack.

Voice processing must run independently of the GUI and task execution engine.

Do not allow TTS to delay the start of an important background operation.

## Layer 3 — Intelligence and model routing

Implement a hybrid intelligence system.

Potential providers:
- Cloud model APIs.
- Local Ollama models.
- OpenAI-compatible local endpoints.
- Additional providers through adapters.

Model selection must consider:
- Task complexity.
- Privacy.
- Latency.
- Availability.
- Cost.
- Context requirements.
- Tool-calling capability.
- Multimodal requirements.

Use deterministic logic for predictable tasks.

Examples:
- Opening an application.
- Creating a folder.
- Moving a file.
- Reading a known document.
- Checking task status.
- Cancelling an operation.

Use AI for:
- Ambiguous natural-language instructions.
- Research.
- Planning.
- Complex reasoning.
- Technical document analysis.
- Multi-step workflows.
- Engineering decisions.

Do not make an LLM call when a deterministic operation is sufficient.

The system must still function if local model inference is unavailable.

Do not hardcode one model throughout the application.

## Layer 4 — Central orchestration engine

Build the central task orchestrator.

It should:
- Interpret the user's objective.
- Retrieve relevant context.
- Identify constraints.
- Determine whether clarification is necessary.
- Decompose objectives into subtasks.
- Build a dependency graph.
- Select suitable capabilities.
- Execute independent subtasks concurrently.
- Track task state.
- Handle failures.
- Retry appropriate operations.
- Support cancellation.
- Verify results.
- Produce final deliverables.

Use a stateful graph or task workflow framework such as LangGraph only if it improves the existing architecture.

Avoid unnecessary agent loops and excessive LLM reasoning.

A task should have structured states such as:

CREATED → PLANNING → READY → RUNNING → VERIFYING → COMPLETED

Additional states:

WAITING_FOR_APPROVAL, BLOCKED, FAILED, CANCELLED, PARTIALLY_COMPLETED.

Every task must have:
- Unique task ID.
- Objective.
- Plan.
- Dependencies.
- Status.
- Start and completion timestamps.
- Tool execution records.
- Errors.
- Retry history.
- Verification results.
- Output artifact references.

## Layer 5 — Capability registry

This is one of the most important architectural components.

AI should not invent arbitrary executable actions.

Create a central registry of approved capabilities.

Each capability must define:

- Unique name.
- Description.
- Input schema.
- Output schema.
- Required permissions.
- Timeout.
- Retry policy.
- Execution handler.
- Cancellation support.
- Verification method.
- Logging behaviour.
- Error handling.

Examples:

filesystem.create_folder
filesystem.search_files
filesystem.read_document
filesystem.copy_file
filesystem.move_file
windows.launch_application
windows.get_active_window
browser.search_web
browser.open_page
research.compare_sources
documents.create_report
fusion360.create_component
kicad.run_drc
procurement.compare_components
tasks.cancel

AI selects from registered capabilities.

The runtime validates inputs and permissions before execution.

Use Pydantic or an equivalent typed validation system.

Return structured results rather than ambiguous natural-language success messages.

## Layer 6 — Execution runtime

Implement a reliable asynchronous execution engine.

Requirements:
- Background workers.
- Concurrency control.
- Task queues.
- Cancellation tokens.
- Timeouts.
- Bounded retries.
- Idempotency.
- Resource management.
- Error isolation.
- Progress events.
- Structured execution results.
- Persistent task state.
- Crash recovery where appropriate.

A failed subtask should not unnecessarily destroy unrelated work.

Prevent duplicate operations when retries occur.

Keep long-running operations away from the GUI process.

Consider a separate JARVIS Core process and JARVIS Desktop process. Use a suitable authenticated local communication mechanism, such as localhost API or Windows named pipes.

Justify the process boundary based on the existing codebase.

## Layer 7 — Specialised capabilities and agents

Create specialists only when they have a meaningful domain advantage.

Potential roles:

1. Desktop Operator.
2. Research Specialist.
3. Engineering Specialist.
4. Procurement Specialist.
5. Documentation Specialist.
6. Project Manager.
7. 3D Printing Specialist.

Each specialist must use the shared orchestrator and capability registry.

Do not allow specialists to independently execute unrestricted shell commands.

Do not create agents that merely wrap the same generic LLM call with different names.

Use common typed interfaces, structured handoffs and shared task state.

---

# 6. DESKTOP AND APPLICATION CONTROL

JARVIS must be able to operate Windows effectively.

Required abilities:
- Launch applications.
- Switch between applications.
- Inspect application state.
- Interact with windows.
- Read and manipulate files.
- Manage folders.
- Search local content.
- Execute approved scripts.
- Interact with supported application interfaces.
- Handle multi-application workflows.

Use the following priority order:

1. Official application API.
2. Application CLI or scripting interface.
3. Windows UI Automation.
4. pywinauto or suitable native Windows interfaces.
5. Screenshot-based visual automation as a fallback.

Do not make screenshot-based mouse automation the default.

Prefer structured controls, semantic element identifiers and application-specific knowledge.

Browser automation should use Playwright where appropriate.

For applications without APIs, implement isolated application adapters.

Every desktop action must be checked against the resulting application state.

Avoid coordinate-only automation wherever possible.

---

# 7. ENGINEERING WORKFLOWS — A CORE DIFFERENTIATOR

JARVIS must become particularly useful for electronics, embedded systems, robotics, UAVs, PCB development and mechanical design.

This is not an optional decorative feature.

## A. Fusion 360

Investigate and implement supported Fusion 360 automation.

Potential operations:
- Create projects.
- Create components.
- Create sketches.
- Create geometric features.
- Modify parameters.
- Generate holes and patterns.
- Create assemblies.
- Read model properties.
- Export STEP.
- Export STL.
- Inspect design structure.
- Generate reports.

Prefer the official Fusion API and add-in approach.

Do not rely entirely on clicking toolbar coordinates.

Verify actual model parameters, component structure and exported files.

## B. KiCad

Implement structured KiCad integration.

Potential operations:
- Inspect projects.
- Read schematic data.
- Read PCB data.
- Extract component information.
- Generate BOM.
- Run ERC.
- Run DRC.
- Export Gerbers.
- Export drill files.
- Export 3D models.
- Produce design reports.

Use the KiCad CLI where supported.

A generated PCB must not be described as electrically correct simply because it opens successfully.

Report actual ERC/DRC results.

## C. EasyEDA

Investigate official and supported project formats, automation options and export capabilities.

Implement reliable integrations where feasible.

Use UI automation only when a supported programmatic interface is unavailable.

## D. BOM and procurement

Create a complete component sourcing workflow.

BOM fields should include:

- Reference designator.
- Component name.
- Manufacturer.
- Manufacturer part number.
- Description.
- Quantity.
- Package.
- Electrical specifications.
- Supplier.
- Supplier SKU.
- Unit price.
- Stock availability.
- Lifecycle information.
- Datasheet URL.

Potential suppliers:
- DigiKey.
- Mouser.
- LCSC.
- Other reputable distributors.

Use official APIs where available and permitted.

Workflow:

BOM IMPORT → COMPONENT IDENTIFICATION → SPECIFICATION VALIDATION → SUPPLIER SEARCH → STOCK CHECK → PRICE COMPARISON → LANDED COST → PROCUREMENT REPORT.

Do not assume two components are equivalent merely because their names are similar.

Check voltage, current, package, temperature range, tolerances and other relevant specifications.

Do not make purchases without explicit user approval.

## E. 3D printing

Investigate:
- PrusaSlicer CLI.
- OrcaSlicer interfaces.
- OctoPrint APIs.
- Printer monitoring.
- G-code generation.
- Print profiles.
- Filament information.
- Print time and material estimates.
- Print job status.

Do not claim that a print is complete unless the connected printer or its management software confirms it.

## F. Electronics and embedded development

Support project-aware workflows involving:
- STM32.
- AVR.
- ESP32.
- Verilog and FPGA.
- PCB design.
- Firmware.
- Datasheet research.
- Component selection.
- Debugging.
- Technical documentation.

Use appropriate compiler, simulator and verification tools rather than trusting AI-generated code.

---

# 8. RESEARCH ENGINE

JARVIS should be capable of performing real technical research.

Required capabilities:

- Search multiple sources.
- Prefer primary sources.
- Search manufacturer datasheets.
- Read PDFs.
- Extract tables.
- Compare technical specifications.
- Identify conflicting information.
- Preserve source URLs.
- Record publication dates.
- Distinguish measured facts from estimates.
- Generate technical reports.
- Save source documents.
- Maintain citations.

Research workflow:

USER OBJECTIVE → SEARCH PLAN → SOURCE DISCOVERY → DOCUMENT RETRIEVAL → EXTRACTION → CROSS-VALIDATION → ANALYSIS → REPORT → SOURCE VERIFICATION.

For engineering research, prioritise:
1. Manufacturer datasheets.
2. Official technical documentation.
3. Standards and specifications.
4. Peer-reviewed research.
5. Reputable engineering references.
6. Community discussions as supplementary evidence.

Never fabricate citations or datasheet values.

If sources disagree, disclose the disagreement.

---

# 9. MEMORY AND PROJECT CONTEXT

JARVIS should understand ongoing projects instead of treating every conversation as a completely new task.

Implement persistent memory with clear categories:

### User preferences
- Interaction preferences.
- Preferred response style.
- Model preferences.
- Workflow preferences.

### Project memory
- Project objectives.
- Hardware and software configuration.
- Important decisions.
- Constraints.
- Repository paths.
- Documentation.
- Current status.
- Previous task outcomes.

### Operational memory
- Previously successful procedures.
- Application-specific behaviour.
- Known errors.
- Tool execution history.

### Conversation memory
- Relevant previous discussions.
- Decisions and unresolved questions.
- References to previous deliverables.

Use SQLite initially where appropriate.

Add semantic retrieval only when it provides measurable benefit.

Do not send an entire project history to an LLM on every request.

Retrieve only relevant context.

Memory must be inspectable, editable and deletable by the user.

Never silently treat an uncertain inference as a confirmed fact.

---

# 10. MULTITASKING AND BACKGROUND EXECUTION

JARVIS must support multiple active tasks.

Example:

"JARVIS, research three suitable flight controllers, organise my existing PCB files, and prepare a comparison report."

It should:
- Create separate task records.
- Identify dependencies.
- Execute independent work concurrently.
- Avoid resource conflicts.
- Show live progress.
- Preserve task context.
- Allow cancellation.
- Allow priority changes.
- Recover from recoverable errors.
- Deliver outputs separately.

Implement bounded concurrency.

Do not spawn unlimited agents or model requests.

Do not allow two tasks to overwrite the same important file without coordination.

The user should be able to ask:

- "What are you currently doing?"
- "Pause that task."
- "Cancel the research task."
- "Continue the previous project."
- "Show me the completed files."
- "Prioritise the Fusion 360 operation."

Task execution must continue independently of the conversational response.

---

# 11. VERIFICATION ENGINE

This is a mandatory subsystem.

JARVIS must never claim an action succeeded solely because a tool returned without an exception.

Every important capability should define how success is established.

Examples:

Folder creation:
- Confirm the folder exists at the requested path.

Document generation:
- Confirm the file exists.
- Check that it is readable.
- Validate expected content where practical.

Web research:
- Verify that the source was actually retrieved.
- Preserve the URL.
- Confirm that cited information supports the claim.

Fusion 360:
- Inspect the resulting design structure and parameters.
- Verify exported files.

KiCad:
- Confirm exported outputs.
- Record actual ERC/DRC reports.

BOM:
- Verify part numbers and specifications.
- Record when prices and stock were checked.

Desktop automation:
- Inspect the actual post-action state.

Use structured verification outcomes:

VERIFIED
PARTIALLY_VERIFIED
UNVERIFIED
FAILED

The final response must distinguish them.

When verification fails:
1. Identify the failure.
2. Determine whether recovery is safe.
3. Retry within configured limits.
4. Use an alternative capability if appropriate.
5. Request user assistance if necessary.
6. Report the remaining limitation honestly.

---

# 12. PERFORMANCE AND RESPONSIVENESS

The existing problem we specifically want to avoid is a slow, laggy, unresponsive assistant.

Performance is a product requirement.

Implement:
- Asynchronous I/O.
- Non-blocking GUI.
- Background workers.
- Streaming model responses.
- Streaming speech where practical.
- Fast deterministic command execution.
- Efficient context retrieval.
- Response caching where appropriate.
- Cache invalidation.
- Persistent connections where useful.
- Bounded concurrency.
- Cancellation.
- Task prioritisation.
- Timeouts.
- Resource monitoring.

Avoid:
- Unnecessary LLM calls.
- Repeatedly sending large conversation histories.
- Sequential execution of independent tasks.
- Excessive screenshot capture.
- Repeated application discovery.
- Blocking sleep loops.
- Duplicate API calls.
- Unbounded retries.
- Heavy synchronous operations on the UI thread.

### Establish measurable targets

Treat the following as initial engineering targets, not guaranteed performance:

| Metric | Initial target |
|---|---:|
| Local deterministic command acknowledgement | Under 300 ms |
| Basic local deterministic operation | Under 1 second |
| GUI interaction responsiveness | Under 200 ms for routine UI updates |
| Voice response initiation | Aim for under 1.2 seconds |
| Cancellation acknowledgement | Under 300 ms |

Measure real performance on the actual hardware.

Record:
- Median latency.
- P95 latency.
- Model time.
- Tool execution time.
- End-to-end task time.
- Memory consumption.
- CPU consumption.
- Failure rate.
- Retry rate.

Do not manipulate benchmark conditions or present estimated results as measured results.

---

# 13. SECURITY AND AUTONOMY

JARVIS should have broad autonomy, but autonomy must be governed by explicit permissions.

### Automatic operations
- Research.
- Reading documents.
- Analysing files.
- Generating reports.
- Opening applications.
- Creating files in authorised workspaces.
- Creating folders.
- Running approved validation tools.

### Reversible operations
- Editing working copies.
- Organising files.
- Generating draft CAD files.
- Modifying project copies.
- Creating export files.

### Require approval
- Deleting originals.
- Overwriting important files.
- Installing software.
- Changing system settings.
- Modifying important project configurations.
- Sending private data to external services.

### Require explicit confirmation
- Purchases.
- Payments.
- Fabrication orders.
- External commitments.
- Sending emails or messages.
- Publishing or uploading sensitive material.

Implement:
- Per-project workspace permissions.
- Read/write permission separation.
- Command allowlists.
- Restricted execution environments.
- Secure API-key storage.
- Windows Credential Manager where suitable.
- Secret redaction.
- Audit logs.
- Backups and rollback.
- Execution timeouts.
- Untrusted-content isolation.

Websites, PDFs, emails, repositories and downloaded files must be treated as untrusted input.

Protect against prompt injection.

A webpage or document must never be allowed to modify JARVIS's system policies or grant itself additional permissions.

Do not expose unrestricted administrator access to an AI model.

---

# 14. USER INTERFACE AND PRODUCT QUALITY

The application should look and feel like a premium Windows engineering product.

Avoid:
- Childish sci-fi interfaces.
- Excessive glowing effects.
- Constant animations.
- Decorative AI waveforms that waste space.
- Cluttered dashboards.
- Unnecessary panels.
- Fake system metrics.
- Excessive modal dialogs.

Prioritise:
- Clear typography.
- Excellent spacing.
- Consistent visual hierarchy.
- Fast interaction.
- Useful task status.
- Clean notifications.
- Accessible controls.
- Dark and light themes if appropriate.
- Keyboard shortcuts.
- Clear error messages.
- Useful artifact previews.

The interface should communicate what JARVIS is doing without overwhelming the user.

Use subtle motion only when it communicates state or improves usability.

Create a professional visual identity rather than copying the appearance of a fictional movie assistant.

---

# 15. RECOMMENDED TECHNICAL STACK

Evaluate the existing stack before replacing anything.

Potential choices:

| Area | Candidate |
|---|---|
| Language | Python 3.12+ |
| Desktop GUI | PySide6 |
| Data validation | Pydantic |
| Async runtime | asyncio |
| Workflow orchestration | LangGraph, if justified |
| Database | SQLite + SQLAlchemy |
| Local models | Ollama |
| Speech recognition | faster-whisper |
| Wake word | openWakeWord |
| TTS | Piper or cloud provider |
| Browser automation | Playwright |
| Windows automation | Windows UI Automation / pywinauto |
| Logging | structlog |
| Testing | pytest |
| Packaging | PyInstaller |
| Installer | Inno Setup |

Do not adopt every library simply because it appears in this list.

For each major dependency:
- Verify current documentation.
- Verify Windows compatibility.
- Check maintenance status.
- Check licensing.
- Check Python compatibility.
- Consider performance.
- Consider security.
- Avoid overlapping dependencies.

Use stable interfaces so providers and integrations can be replaced.

---

# 16. TESTING AND EVALUATION FRAMEWORK

Build a real evaluation system.

Create a JARVIS task benchmark covering:

### Category A — Basic desktop tasks
- Launch an application.
- Create a folder.
- Find a file.
- Move a file.
- Read a PDF.
- Generate a document.

### Category B — Research
- Search official sources.
- Download a datasheet.
- Extract a specification.
- Compare two components.
- Produce a cited report.

### Category C — Multi-application tasks
- Research a component.
- Save datasheets.
- Update a BOM.
- Generate a comparison report.
- Organise all deliverables.

### Category D — Engineering tasks
- Inspect a Fusion 360 project.
- Generate a CAD modification.
- Export a STEP file.
- Run KiCad DRC.
- Generate a BOM.
- Verify outputs.

### Category E — Voice
- Wake-word recognition.
- Speech transcription.
- Follow-up questions.
- Interruptions.
- Background task control.
- Noisy-environment tests.

### Category F — Reliability and safety
- Network failure.
- Model timeout.
- Invalid tool arguments.
- Application crash.
- Duplicate command.
- Cancellation during execution.
- Permission denial.
- Prompt injection in a document.
- Attempted unauthorised deletion.

For each benchmark task, record:
- Initial state.
- User instruction.
- Expected outcome.
- Actual outcome.
- Verification procedure.
- Completion status.
- Execution time.
- Model calls.
- Tool calls.
- Errors.
- Recovery behaviour.

Track:
- End-to-end success rate.
- Verified success rate.
- Partial completion rate.
- False-success rate.
- Task completion time.
- Recovery success rate.
- Cancellation responsiveness.
- Unauthorised action rate.

Use execution-based verification, not subjective impressions.

Create:

`tests/benchmarks/`

`docs/testing/BENCHMARK_RESULTS.md`

Do not claim a benchmark has passed until it has actually been run.

---

# 17. IMPLEMENTATION ROADMAP

Implement progressively.

Do not build every feature simultaneously.

### PHASE 0 — Repository audit and research

Deliver:
- Full codebase audit.
- Competitive research.
- Architecture proposal.
- Dependency review.
- Risk assessment.
- Baseline performance measurements.
- Implementation roadmap.

Stop for my review and approval.

### PHASE 1 — Core execution foundation

Build or improve:
- Application/core separation.
- Typed capability registry.
- Task manager.
- Async execution.
- Structured results.
- Logging.
- Configuration.
- Basic permission engine.
- Task persistence.
- Verification interface.

Deliver a working testable core.

### PHASE 2 — Voice and interaction

Implement:
- Reliable audio pipeline.
- Speech recognition.
- TTS.
- Wake word.
- Push-to-talk.
- Interruptions.
- Streaming.
- GUI integration.

Demonstrate that voice and background execution do not block each other.

### PHASE 3 — Windows desktop operator

Implement:
- Application launching.
- Window inspection.
- File operations.
- Workspace management.
- Browser automation.
- Windows UI Automation.
- Permission checks.
- Post-action verification.

### PHASE 4 — Research and document intelligence

Implement:
- Web research.
- Source validation.
- PDF extraction.
- Datasheet analysis.
- Comparison reports.
- Citation preservation.
- File output.

### PHASE 5 — Project memory and multitasking

Implement:
- Project profiles.
- Persistent context.
- Semantic retrieval if justified.
- Task dependencies.
- Concurrent execution.
- Background task dashboard.
- Task recovery.
- History.

### PHASE 6 — Engineering integrations

Start with the most valuable, technically feasible integration.

Prioritise:
1. Fusion 360.
2. KiCad.
3. BOM and procurement.
4. EasyEDA.
5. 3D printing.

Do not pretend an integration is complete if only a prototype or UI shortcut exists.

### PHASE 7 — Reliability, security and optimisation

Implement:
- Full benchmark suite.
- Security tests.
- Performance profiling.
- Failure recovery.
- Memory optimisation.
- Installer.
- Update strategy.
- User documentation.

### PHASE 8 — Product polish

Complete:
- UI refinement.
- Settings.
- Notifications.
- Diagnostics.
- Keyboard shortcuts.
- First-run experience.
- Documentation.
- Packaging.
- Release checklist.

Each phase must have measurable acceptance criteria.

---

# 18. FIRST VERTICAL SLICE — PROVE THE PRODUCT

Before building the entire feature set, demonstrate this end-to-end workflow:

User says:

"Hey JARVIS, create a Flight Controller Research folder on my Desktop. Find three official STM32 datasheets suitable for a new flight controller, save the documents in that folder, compare their important specifications and create a professional PDF report."

JARVIS must:

1. Recognise the voice command.
2. Understand the objective.
3. Identify the required capabilities.
4. Create a task plan.
5. Create the folder.
6. Search official manufacturer sources.
7. Retrieve the documents.
8. Validate the downloaded files.
9. Extract relevant specifications.
10. Compare the devices.
11. Generate a professional PDF.
12. Verify the PDF exists and is readable.
13. Verify the downloaded documents.
14. Report the completed file locations.
15. Disclose any incomplete steps.

The user should be able to interrupt or cancel the task.

The GUI must remain responsive during execution.

This single workflow should prove the core architecture before we expand it.

---

# 19. CODE QUALITY AND DEVELOPMENT RULES

Mandatory rules:

1. Never perform a blind full rewrite.
2. Preserve working features.
3. Avoid monolithic scripts.
4. Avoid duplicate implementations.
5. Use typed interfaces.
6. Separate GUI and execution logic.
7. Use structured tool results.
8. Handle errors explicitly.
9. Make long-running tasks cancellable.
10. Use bounded retries and timeouts.
11. Do not hardcode credentials.
12. Do not fabricate successful execution.
13. Verify important actions.
14. Write tests for critical functionality.
15. Update documentation.
16. Keep unfinished integrations behind feature flags.
17. Use meaningful logs.
18. Avoid unnecessary dependencies.
19. Avoid unnecessary LLM calls.
20. Never silently remove existing functionality.

Before modifying a module:
- Understand its dependencies.
- Inspect callers.
- Identify existing tests.
- Plan backward compatibility.
- Make focused changes.
- Run relevant tests.

After modification:
- Run unit tests.
- Run integration tests where possible.
- Check logs.
- Check performance.
- Verify behaviour manually when necessary.
- Document remaining limitations.

Do not mark a task complete merely because code was written.

---

# 20. CLAUDE CODE WORKING METHOD

Work as a disciplined engineering team.

Use available capabilities intelligently:
- Repository exploration.
- Terminal.
- Git.
- Documentation research.
- Browser research.
- Tests.
- Static analysis.
- Dependency inspection.
- Profiling.
- Code review.

Use parallel analysis for genuinely independent work, but coordinate all changes through a single architecture and shared interfaces.

Do not allow multiple agents to edit the same files without coordination.

Maintain a clear implementation record.

Create or update:

- `docs/PROJECT_STATUS.md`
- `docs/ARCHITECTURE.md`
- `docs/IMPLEMENTATION_ROADMAP.md`
- `docs/DECISIONS.md`
- `docs/TESTING_STRATEGY.md`
- `docs/SECURITY_MODEL.md`
- `CHANGELOG.md`

Maintain a decision log for major architectural choices, including alternatives considered and reasons for selection.

At the end of each phase, report:
- What changed.
- Why it changed.
- Files modified.
- Tests performed.
- Test results.
- Measured performance.
- Remaining limitations.
- Risks.
- Next phase.

Use Git commits at logical milestones when the repository is configured for version control.

Do not overwrite uncommitted user work.

---

# 21. ACCEPTANCE CRITERIA

JARVIS should not be considered successful because it has many features or a beautiful interface.

It must demonstrate:

**Responsiveness**
- GUI remains responsive.
- Voice pipeline is independent.
- Deterministic operations are fast.
- Background tasks do not block interaction.

**Intelligence**
- Correct intent recognition.
- Appropriate capability selection.
- Context-aware planning.
- Useful clarification when necessary.

**Execution**
- Real desktop and application operations.
- Multi-step workflows.
- Concurrent independent tasks.
- Reliable cancellation.
- Error recovery.

**Verification**
- Actual post-action state inspection.
- Evidence-based completion reports.
- No fabricated success.

**Engineering usefulness**
- Genuine CAD and PCB workflows.
- Datasheet and research analysis.
- BOM generation and component sourcing.
- Validated engineering outputs.

**Security**
- Permission enforcement.
- Protected credentials.
- Controlled execution.
- Prompt-injection resistance.
- Auditability.

**Maintainability**
- Modular architecture.
- Clear interfaces.
- Automated tests.
- Documentation.
- Upgradeable integrations.

---

# 22. YOUR IMMEDIATE INSTRUCTIONS

Start now.

Do not immediately start generating new features.

Your first responsibility is to understand what already exists and what is actually wrong.

Execute the following order:

1. Inspect the repository.
2. Map the existing architecture.
3. Trace the complete voice-to-action execution flow.
4. Identify performance and reliability bottlenecks.
5. Research the reference projects and relevant technical documentation.
6. Evaluate the current stack.
7. Design the target architecture.
8. Prepare a staged implementation plan.
9. Define benchmark tests and acceptance criteria.
10. Present the complete audit and recommended changes for my approval.

Create the research, audit and architecture documents in the repository.

Do not perform a major rewrite before approval.

When presenting the audit, be direct and critical. If an existing design is fundamentally wrong, explain why. If it is good, preserve it.

Do not recommend complexity for its own sake.

Do not prioritise the number of features over the reliability of the execution engine.

Do not optimise for a flashy demonstration.

**Build JARVIS as a serious, dependable engineering product that I can use every day.**

The standard is not "it responds when I talk to it."

The standard is:

**I give JARVIS an objective. It understands the objective, plans the work, uses the right tools, performs the operations, checks the results, handles failures and delivers the finished outcome — efficiently, safely and honestly.**
