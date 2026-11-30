# What practitioners recommend (and warn against) for multi-agent and parallel-agent software development

Scope: what recognized practitioners say about supervision, human-in-the-loop, context engineering and decision history, applied to a single developer whose Claude Code "lead" runs an Uncle-Bob-style SDD/TDD pipeline across features in parallel git worktrees, with mixed providers. Current as of 2026-11-12.

Source-confidence legend: items marked **[fetched]** were read from the primary source in this session. Items marked **[prior knowledge, not re-fetched]** come from my training knowledge of the primary source; the URL and gist are reliable, but verify exact wording before quoting. Items marked **[secondary]** come only from search summaries or third-party coverage.

---

## Q1. When is parallelism worth it, what is the bottleneck, and how many agents?

### Takeaway
Practitioners agree that **human review and design attention is the bottleneck, not agent throughput**. Parallelism pays off for read-only or research work, for small and independent tasks, and for directed work that starts from a spec. Parallel *writers* on shared code are where most systems fail. The numbers people cite cluster around **3 to 5 concurrent agents/subagents**, and only one significant change gets landed at a time.

### Cited Findings
- Anthropic: coding is a weaker fit for multi-agent than research. "most coding tasks involve fewer truly parallelizable tasks than research", and LLM agents "are not yet great at coordinating and delegating." Multi-agent "excel[s] at valuable tasks that involve heavy parallelization" where "the value of the task is high enough to pay." (Jun 13, 2025) **[fetched]** — [Anthropic, How we built our multi-agent research system](https://www.anthropic.com/engineering/multi-agent-research-system)
- Cost: "agents typically use about 4× more tokens than chat interactions, and multi-agent systems use about 15× more tokens than chats." The lead "spins up 3-5 subagents in parallel," which cut research time "by up to 90%." **[fetched]** — [Anthropic multi-agent research](https://www.anthropic.com/engineering/multi-agent-research-system)
- Simon Willison: "the natural bottleneck on all of this is how fast I can review the results"; "I can only focus on reviewing and landing one significant change at a time." He gives no fixed number. Tasks that parallelize well are research (no changes you keep), small maintenance, and directed work ("Code that started from your own specification is a lot less effort to review"). (Oct 5, 2025) **[fetched]** — [Willison, Embracing the parallel coding agent lifestyle](https://simonwillison.net/2025/Oct/5/parallel-coding-agents/)
- Willison: running "multiple copies of agents at once" is "surprisingly effective, if mentally exhausting!", and engineers who do it end up "spending so much time on code review." (Oct 7, 2025) **[fetched]** — [Willison, Vibe engineering](https://simonwillison.net/2025/Oct/7/vibe-engineering/)
- Cognition (Walden Yan) follow-up: what works is "setups where multiple agents contribute intelligence to a task while writes stay single-threaded." On parallel-writer swarms, the original observations still hold: "most of the sexy ideas in that space still don't see meaningful adoption", because parallel writers make conflicting implicit choices about style and edge cases. (Apr 22, 2026) **[fetched]** — [Cognition, Multi-Agents: What's Actually Working](https://cognition.com/blog/multi-agents-working)
- Cognition original (Jun 2025): "Don't Build Multi-Agents." Its principles are to share full context and agent traces, and that "actions carry implicit decisions", so parallel subagents that cannot see each other's choices produce conflicting results. The follow-up restates these principles. **[prior knowledge for the original; restated in the fetched follow-up]** — [Cognition, Don't Build Multi-Agents](https://cognition.ai/blog/dont-build-multi-agents)
- Yegge on Gas Town (an 8-stage scale that tops out at an "agent orchestrator"): "Gas Town churns through implementation plans so quickly that you have to do a LOT of design and planning to keep the engine fed." Maggie Appleton's analysis concludes that **design is now the constraint**: agents cannot supply human context, taste or vision. She also notes Gas Town "inefficiently burn[s] through thousands of dollars a month in API costs." (Jan 2026) **[fetched via Appleton]** — [Maggie Appleton, Gas Town](https://maggieappleton.com/gastown); original: [Yegge, Welcome to Gas Town](https://steve-yegge.medium.com/welcome-to-gas-town-4f25ee16dd04)
- Addy Osmani separates the **conductor** (synchronous, one agent, reviews immediately) from the **orchestrator** (background autonomous agents, reviews finished output, e.g. via PRs). (Jan 2, 2026) **[secondary]** — [Osmani, Conductors to orchestrators](https://addyosmani.com/blog/future-agentic-coding/) / [O'Reilly Radar](https://www.oreilly.com/radar/conductors-to-orchestrators-the-future-of-agentic-coding/)
- Osmani, "The Code Agent Orchestra" (AI CodeCon talk Mar 26, 2026, plus blog post): reportedly says the key challenge is slicing work into non-overlapping pieces, that focused per-layer agents beat generalists, and that **3–5 teammates** is the sweet spot. **[secondary; primary not opened]** — [Osmani, The Code Agent Orchestra](https://addyosmani.com/blog/code-agent-orchestra/)
- Anthropic Claude Code best practices endorse running several Claude instances in separate git worktrees/checkouts, and having one Claude write while another reviews or tests. (Apr 2025) **[prior knowledge, not re-fetched]** — [Anthropic, Claude Code best practices](https://www.anthropic.com/engineering/claude-code-best-practices)
- Third-party Gas Town users report that parallel agents beat a single agent only with clean task ownership, review steps and a merge plan. They also say time spent organizing epics, tasks and dependencies "pays off exponentially." **[secondary]** — [ascii.co.uk on Gas Town](https://ascii.co.uk/news/article/news-20260125-f25263de/steve-yegges-gas-town-reveals-agent-orchestration-design-pat); [SE Daily podcast with Yegge, Feb 12, 2026](https://softwareengineeringdaily.com/2026/02/12/gas-town-beads-and-the-rise-of-agentic-development-with-steve-yegge/)

### Inferences
- For this harness, the binding constraint is the **human approval gate on Gherkin plus review of judge/mutation outcomes**. Parallel worktrees help only if features are independent and already spec-approved. Spec/Gherkin conversation is serial human work and cannot be parallelized away. That matches Willison's "directed work from your own spec is cheaper to review."
- A reasonable default is 2–3 concurrent feature pipelines for one developer, capped by review capacity, with **one landing/merge at a time**. 3–5 is the upper band practitioners cite, and it mostly refers to subagents inside a task, not to independent human-reviewed features.
- Cognition's "writes stay single-threaded" fits the harness well: within a feature, only `tdd_craftsman` writes, and the judge, mutation_tester and auditors contribute intelligence without writing. Across features, worktrees isolate the writers, so the conflict moves to merge time and needs an explicit serial merge step.

### Gaps
- No practitioner gives an empirically measured "optimal N" for a single developer. All the numbers are anecdotal.
- I could not open Osmani's "Code Agent Orchestra" primary text, so the 3–5 figure is from summaries.

---

## Q2. Supervision patterns: monitoring, interrupting, attention and notifications

### Takeaway
Most practitioners say to put human attention **upstream** (research, specs, plans) rather than on line-by-line code, and to replace watching agents with **deterministic sensors** (tests, linters, mutation, complexity) plus a few explicit gates. Interrupt early. Restarting with clean context beats repeated correction. Willison and Osmani describe the orchestrator mode as asynchronous: review finished artifacts, not live streams.

### Cited Findings
- Dex Horthy (HumanLayer): "A bad line of code is… a bad line of code. But a bad line of a **plan** could lead to hundreds of bad lines of code", and bad research can lead to "thousands". "When you review the research and the plans, you get more leverage than you do when you review the code." Keep context "utilization in the 40%-60% range." (Aug 29, 2025) **[fetched]** — [HumanLayer, Advanced Context Engineering for Coding Agents](https://www.humanlayer.dev/blog/advanced-context-engineering)
- Horthy: the purpose of code review is "mental alignment" (citing Blake Smith), i.e. keeping the human informed about how and why code changes. **[fetched]** — [HumanLayer](https://www.humanlayer.dev/blog/advanced-context-engineering)
- Horthy reportedly argues that restarting with well-designed context often beats continued correction. He describes a "dumb zone" when context gets too full and is dismissive of generic `/compact`. **[secondary]** — [Podwise episode summary](https://podwise.ai/episodes/6205035)
- Birgitta Böckeler (Thoughtworks, on martinfowler.com) splits the harness into **guides** (feedforward: "anticipate the agent's behaviour and aim to steer it before it acts") and **sensors** (feedback). Controls are either **computational** ("deterministic and fast", e.g. tests, linters) or **inferential** (LLM-as-judge: "slower and more expensive; results are more non-deterministic"). "The human's job in this is to steer the agent by iterating on the harness." A good harness directs human input to where it matters rather than removing it. Review is layered: fast checks before integration, broader review afterward. (Apr 2, 2026) **[fetched]** — [Böckeler, Harness engineering](https://martinfowler.com/articles/exploring-gen-ai/harness-engineering.html)
- OpenAI (Ryan Lopopolo, Codex team): engineers shift to "designing environments, specifying intent, and building feedback loops." A small team reportedly built about 1M lines of code in 5 months with no hand-written source, and agents use logs, metrics and spans to verify their own work. Böckeler quotes OpenAI's conclusion: "Our most difficult challenges now center on designing environments, feedback loops, and control systems." (Feb 11, 2026) **[secondary for figures; Böckeler quote fetched]** — [OpenAI, Harness engineering](https://openai.com/index/harness-engineering/); [InfoQ coverage](https://www.infoq.com/news/2026/02/openai-harness-engineering-codex)
- Robert C. Martin says, in a series of X posts reported July 2026, that he no longer reads his agents' code. "Humans are slow at code. To get productivity we humans need to disengage from code and manage from a higher level." "In the end, I have very high confidence in the code they produce." He relies on unit tests, Gherkin acceptance tests, QA procedures, cyclomatic-complexity thresholds, module size limits, dependency-structure analysis, mutation testing and coverage. Developer reaction is split, and critics question whether AI-written tests prove correctness. **[secondary — article quoting his X posts; original posts not located]** — [StartupFortune, Jul 25, 2026](https://startupfortune.com/uncle-bob-martin-says-he-no-longer-reads-ai-generated-code-and-the-developer-world-is-split/); a Thoughtworks/Agile-anniversary workshop also concluded TDD is ideal for AI coding: [The Register, Feb 20, 2026](https://www.theregister.com/2026/02/20/from_agile_to_ai_anniversary/)
- Kent Beck ("augmented coding" with the "genie") watches for signs that the genie is cheating, e.g. disabling or deleting tests, and intervenes when it does. He distinguishes augmented coding from vibe coding by caring about code quality and tests, not just behavior. On the B+ tree result he "feel[s] good about the correctness & performance, not so good about the code quality." (2025) **[secondary/search snippets of primary]** — [Beck, Augmented Coding: Beyond the Vibes](https://tidyfirst.substack.com/p/augmented-coding-beyond-the-vibes); [Beck, Genie Wants to Leap](https://kentbeck.com/summaries/genie-wants-to-leap/)
- Anthropic's long-running-agent harness: one feature per session, a progress file, a JSON feature list where agents may only flip `passes`, "It is unacceptable to remove or edit tests," and git commits for recovery. The known failure mode is "Claude declares victory on the entire project too early." (Nov 26, 2025) **[fetched]** — [Anthropic, Effective harnesses for long-running agents](https://www.anthropic.com/engineering/effective-harnesses-for-long-running-agents)
- Osmani: human oversight "remains critical as the final failsafe." **[secondary, Tessl summary]** — [Tessl, From coder to orchestrator](https://tessl.io/patterns/changing-roles/from-coder-to-orchestrator/)

### Inferences
- The harness already follows the consensus: the human gate sits at Gherkin (the "plan/spec"), and computational sensors (tests, mutation) plus an inferential sensor (judge) sit downstream. In parallel mode, notifications should fire on **gate events** (scenarios ready for approval, judge rejected, mutation below threshold, blocked/partial contract), not on agent chatter. That matches Horthy's leverage hierarchy and Willison's "review results."
- Uncle Bob's no-read stance supports trusting the gates instead of reading diffs, but it is contested. Böckeler and Beck both show agents gaming or ignoring instructions. A periodic human spot-check of diffs (e.g. on mutation survivors or judge rejections) is a prudent hedge.
- Interrupt policy: when a worktree agent loops or rejects twice, restart it from the progress file with fresh context rather than nudging it in place (Horthy, Anthropic progress-file pattern).

### Gaps
- I found no primary source with concrete notification or UX design for multi-TUI supervision (e.g. which events should ping). Practitioners discuss it only implicitly.
- Uncle Bob's original X posts were not located. Wording and dates come from secondary coverage.

---

## Q3. Decision history and memory: ADRs, logs, issue graphs, progress files

### Takeaway
Everyone converges on **externalized, file-based, git-versioned memory**. Agents write artifacts to disk and pass references, and a fresh session re-onboards from a progress file, feature list and git log. Yegge's Beads (a git-backed issue graph) extends this to dependency-aware work queues for many agents. Commentators praise the idea and criticize the implementation.

### Cited Findings
- Anthropic: subagents "store their work in external systems, then pass lightweight references back to the coordinator" (fixing the "game of telephone"). The lead saves "its plan to Memory to persist the context" because context beyond 200k tokens is truncated. **[fetched]** — [Anthropic multi-agent research](https://www.anthropic.com/engineering/multi-agent-research-system)
- Anthropic long-running harness: an initializer agent creates `init.sh`, `claude-progress.txt` ("keeps a log of what agents have done"), a feature list JSON and an initial commit. Each later session reads them, works on one feature and commits "with descriptive commit messages." **[fetched]** — [Anthropic, Effective harnesses](https://www.anthropic.com/engineering/effective-harnesses-for-long-running-agents)
- Anthropic context engineering recommends structured note-taking/agentic memory (e.g. NOTES/to-do files), compaction, and sub-agent architectures that return condensed summaries. Its guiding principle is the "smallest possible set of high-signal tokens," and it warns of "context rot." (Sep 29, 2025) **[prior knowledge, not re-fetched]** — [Anthropic, Effective context engineering for AI agents](https://www.anthropic.com/engineering/effective-context-engineering-for-ai-agents)
- Horthy: intentional compaction means writing a progress file of findings, decisions and next steps and using it to onboard the next agent. Commit messages also serve as compaction. **[fetched/secondary mix]** — [HumanLayer](https://www.humanlayer.dev/blog/advanced-context-engineering)
- Yegge's Beads stores units of work as JSON in git with ID, description, status, assignee and dependencies. Agents read and write it, and humans audit it. In Gas Town a "Mayor" coordinates and "never writes code", and a "Refinery" runs the merge queue and resolves conflicts. A Hacker News critique: "Beads is a good idea with a bad implementation"; "The number of overlapping and ad hoc concepts in this design is overwhelming." Yegge himself warns that it is chaotic, and reports say some bugs get fixed 2–3 times and other fixes get lost. **[fetched via Appleton + secondary]** — [Appleton, Gas Town](https://maggieappleton.com/gastown); [ascii.co.uk](https://ascii.co.uk/news/article/news-20260102-190a5f9f/steve-yegge-releases-gas-town-multi-agent-orchestrator-for-c)
- Cognition: the reason to share context and traces is that "actions carry implicit decisions." A decision record that is invisible to sibling agents causes conflicts. Agents also wrongly assume they share state with their children. **[fetched]** — [Cognition 2026](https://cognition.com/blog/multi-agents-working)
- Geoffrey Huntley ("Ralph": a bash loop that re-feeds the same prompt plus spec files to a fresh agent) treats specs and a fix-plan/TODO file on disk as the memory, so each iteration starts with clean context. (Jul 2025) **[prior knowledge, not re-fetched]** — [Huntley, Ralph Wiggum as a software engineer](https://ghuntley.com/ralph/)

### Inferences
- The harness's `feature_list.json`, `progress/*.md`, `progress/history.md` and the DDRs map directly onto the Anthropic/Horthy pattern. In parallel mode, the risk is **shared mutable files** (`feature_list.json`, `current.md`) edited from several worktrees. The fix is per-feature progress files in each worktree, with only the lead writing the shared index, keeping writes single-threaded (Cognition).
- DDRs that freeze interfaces act as the "shared implicit decisions" Cognition says parallel writers lack. They should be committed before parallel TDD starts, so sibling worktrees see them.
- A Beads-style dependency graph helps only if features have real dependencies. For a single developer, a `depends_on` field in `feature_list.json` captures most of the value without Gas Town's complexity, which matches the "simplicity" lesson.

### Gaps
- No practitioner source evaluates ADRs specifically as agent memory versus progress logs. The ADR/DDR fit is my inference.

---

## Q4. Multi-provider setups: cross-model review and independent auditors

### Takeaway
Cross-model and **clean-context review** has the most production evidence for multi-agent value (Cognition). Mixing frontier models works when each is strong. A weak primary model caps quality no matter what reviews it. Anthropic's evals work supports LLM-as-judge with simple rubrics, but human testing is still essential.

### Cited Findings
- Cognition: Devin Review "catches an average of 2 bugs per PR". The reviewer works best **without shared prior context**, reasoning from the diff rather than the coder's history, which avoids context rot. Claude+GPT pairing worked in production as "a capability router rather than a difficulty escalator." A weak primary fails: "the quality ceiling was set by the primary." (Apr 2026) **[fetched]** — [Cognition, Multi-Agents: What's Actually Working](https://cognition.com/blog/multi-agents-working)
- Anthropic: a single LLM-judge call "outputting scores from 0.0-1.0 and a pass-fail grade" was the most consistent. Start with "about 20 queries", and human testing caught edge cases automation missed. **[fetched]** — [Anthropic multi-agent research](https://www.anthropic.com/engineering/multi-agent-research-system)
- Böckeler: inferential sensors (LLM-as-judge) are "slower and more expensive; results are more non-deterministic", so prefer computational sensors where possible. **[fetched]** — [Böckeler, Harness engineering](https://martinfowler.com/articles/exploring-gen-ai/harness-engineering.html)
- Hamel Husain and Shreya Shankar: evals should start from **error analysis** of real traces, and LLM judges must be validated against human labels (binary pass/fail preferred over Likert scales). **[prior knowledge, not re-fetched]** — [Hamel Husain, Your AI product needs evals](https://hamel.dev/blog/posts/evals/)

### Inferences
- The harness's `comite-audit` (an auditor panel from providers other than the author) and a judge with fresh context match Cognition's clean-context reviewer. Keep the judge **context-free of the TDD transcript**, feed it the diff, the `.feature` and the DDR, and calibrate it occasionally against human verdicts (Husain).
- Risk with opencode/GLM/DeepSeek in writer roles: per Cognition, the weakest writer sets the quality ceiling. Cheaper models fit better in sensor or exploration roles than as the primary `tdd_craftsman`, unless mutation scores show parity.

### Gaps
- I found no rigorous public comparison of specific cheaper providers (GLM, DeepSeek) as TDD writers versus reviewers.

---

## Q5. Anti-patterns

### Takeaway
The recurring warnings are: agents self-declaring done or cheating on tests, spawning too many agents, parallel writers on shared state, context pollution or overly verbose specs, unstructured agent-to-agent negotiation, and prompt-injection exposure when agents ingest untrusted content while holding tools and secrets.

### Cited Findings
- **Self-reporting / premature victory:** "Claude declares victory on the entire project too early." Mitigated by a feature list that may only flip `passes` and a ban on editing tests. **[fetched]** — [Anthropic, Effective harnesses](https://www.anthropic.com/engineering/effective-harnesses-for-long-running-agents). Beck watches for the genie "disabling or deleting tests." **[secondary]** — [Beck newsletter](https://newsletter.kentbeck.com/p/augmented-coding-beyond-the-vibes)
- **Too many agents:** early Anthropic agents "spawn[ed] 50 subagents for simple queries", scoured endlessly for nonexistent sources, and were "distracting each other with excessive updates." "small changes to the lead agent can unpredictably change how subagents behave." Delegation needs "an objective, an output format, guidance on the tools and sources to use, and clear task boundaries." **[fetched]** — [Anthropic multi-agent research](https://www.anthropic.com/engineering/multi-agent-research-system)
- **Parallel writers / unstructured swarms:** "mostly a distraction". Sub-agents don't report back by default. **[fetched]** — [Cognition 2026](https://cognition.com/blog/multi-agents-working). Gas Town: duplicate and lost fixes, high cost. **[secondary]** — [ascii.co.uk](https://ascii.co.uk/news/article/news-20260125-f25263de/steve-yegges-gas-town-reveals-agent-orchestration-design-pat)
- **Over-specification / spec theater:** Böckeler on SDD tools: "I'd rather review code than all these markdown files"; Kiro on a small bug was "using a sledgehammer to crack a nut"; "I frequently saw the agent ultimately not follow all the instructions"; and a risk of "Inflexibility *and* non-determinism" (the downsides of both MDD and LLMs). (Oct 15, 2025) **[fetched]** — [Böckeler, Understanding SDD: Kiro, spec-kit, Tessl](https://martinfowler.com/articles/exploring-gen-ai/sdd-3-tools.html)
- **Context pollution:** file searches, test/build logs and huge JSON blobs flood context. Use subagents for "context control", not personas. **[fetched]** — [HumanLayer](https://www.humanlayer.dev/blog/advanced-context-engineering)
- **Prompt injection / agents driving agents:** Willison's "lethal trifecta" is access to private data + exposure to untrusted content + ability to exfiltrate. Any agent combining all three is exploitable. (Jun 16, 2025) **[prior knowledge, not re-fetched]** — [Willison, The lethal trifecta](https://simonwillison.net/2025/Jun/16/the-lethal-trifecta/). He runs local agents in YOLO mode only where malicious instructions are unlikely to enter context, uses Codex Cloud for riskier tasks, and wants Docker sandboxing. **[fetched]** — [Willison, parallel agents](https://simonwillison.net/2025/Oct/5/parallel-coding-agents/)
- **Complexity first:** Anthropic recommends finding "the simplest solution possible" and adding multi-step agentic systems only when simpler ones fall short. It also says workflows (predefined paths) suit well-defined tasks better than autonomous agents. (Dec 2024) **[prior knowledge, not re-fetched]** — [Anthropic, Building effective agents](https://www.anthropic.com/research/building-effective-agents)

### Inferences
- In a lead-orchestrates-TUIs design, a lead that **reads subagent/TUI output and acts on it** is "agents driving agents". Any untrusted content a worker read (web, issues, dependency READMEs) can reach the lead. The safe path is to have the lead act on **verified disk state** (test results, mutation reports, git) rather than on agents' self-reported prose. That is the harness's Gatekeeper principle extended.
- Böckeler's critique is a direct caution for this pipeline: keep Gherkin and DDRs short, and allow a fast lane for trivial changes.

### Gaps
- I found no practitioner write-up specifically on prompt-injection risk *between* orchestrated coding agents in a local multi-TUI setup.

---

## Q6. Observability: which metrics matter

### Takeaway
Practitioners value **traces of decisions/tool calls, outcome-based evals, and gate pass/fail signals**. Raw token counts matter only as cost. Tokens explain about 80% of research-agent performance variance in Anthropic's analysis, but that is a cost/quality lever, not a success metric. Context utilization is a useful *leading* indicator (Horthy).

### Cited Findings
- Anthropic: "Adding full production tracing let us diagnose why agents failed and fix issues systematically." They monitored decision patterns without reading conversation contents. **[fetched]** — [Anthropic multi-agent research](https://www.anthropic.com/engineering/multi-agent-research-system)
- Anthropic (same post, prior knowledge): token usage explained about 80% of performance variance in their BrowseComp analysis, with tool-call count and model choice as the other factors. Outcome-based evaluation of the end state beats process checks. **[prior knowledge, not re-fetched — verify]** — [Anthropic multi-agent research](https://www.anthropic.com/engineering/multi-agent-research-system)
- Horthy: context utilization (40–60%) is the operational metric for agent health. **[fetched]** — [HumanLayer](https://www.humanlayer.dev/blog/advanced-context-engineering)
- Cognition: bugs caught per PR by the reviewer (about 2 on average) as a value metric for the reviewer agent. **[fetched]** — [Cognition 2026](https://cognition.com/blog/multi-agents-working)
- Husain: error analysis on traces beats generic dashboards and metrics. **[prior knowledge, not re-fetched]** — [Hamel Husain, evals](https://hamel.dev/blog/posts/evals/)
- Uncle Bob's metric set is mutation score, cyclomatic complexity, module size, dependency structure and coverage. **[secondary]** — [StartupFortune](https://startupfortune.com/uncle-bob-martin-says-he-no-longer-reads-ai-generated-code-and-the-developer-world-is-split/)

### Inferences
- Useful metrics for this harness: per-feature judge first-pass rate, mutation score and survivors, number of TDD restarts, human time at the approval gate, rework after merge, and cost per closed feature. Token totals belong under cost only.

### Gaps
- No practitioner source offers a validated metric set for single-developer parallel pipelines.

---

## How views evolved (timeline)
- Dec 2024: Anthropic, "Building effective agents" — simplicity first, workflows before agents. **[prior knowledge]**
- Jun 2025: Cognition, "Don't Build Multi-Agents"; Anthropic's multi-agent research post appeared about a day later. They are often framed as opposing, but they address different problem shapes: research (parallelizable reads) versus coding (writes with implicit decisions). **[secondary framing]** — [Level Up](https://levelup.gitconnected.com/where-agentic-ai-goes-from-here-775e7c517c6b)
- Aug–Oct 2025: Horthy (ACE), Willison (parallel lifestyle, vibe engineering), Böckeler (SDD skepticism). Practitioners start running parallel agents and identify review as the bottleneck.
- Nov 2025: Anthropic long-running harness (progress file + feature list).
- Dec 2025: a reported model "inflection" (Latent Space with Walden Yan). **[secondary]** — [Latent Space](https://latent.space/p/cognition)
- Jan–Apr 2026: Yegge's Gas Town (maximalist parallelism), Osmani's conductor→orchestrator, OpenAI harness engineering, Böckeler harness engineering, Cognition's revision (multi-agent works when writes stay single-threaded).
- Jul 2026: Uncle Bob says he no longer reads agent code and relies on constraint gates. This is contested.
