# AI-generated-code checks (apply to every project)

Contents: principle - the four tiers - checks AIG-01..10 - what not to do

Most code in this team's projects is written with Claude or similar tools. Apply the same engineering standard to AI-written and hand-written code, and add these checks for failure patterns that generation makes more likely. Published studies support the pattern: models invent package names (a USENIX Security 2025 study of 576k samples reported hallucinated packages in at least about 5% of commercial-model and over 20% of open-model outputs, arXiv 2406.10279), produce insecure code in a large share of tasks (Veracode 2025 report; Georgetown CSET 2024), and use outdated APIs (Wang et al., ICSE 2025, arXiv 2406.09834). Quote figures only as the source reports them; see `volatile-facts.md`.

## The four tiers - do not mix them up

1. **Pattern-detectable (scanner leads).** TODO/FIXME, `pass`/`NotImplementedError`/`...` stubs, placeholder values (`your-api-key-here`, `changeme`, `example.com` endpoints), tests with no assert/expect, wildcard IAM, hard-coded keys, `verify=False`, string-built SQL, duplicate dependency declarations, model ids on the retired/alias list. **A hit is a lead.** Read it in context before it becomes a finding.
2. **Semantic review.** Tests whose assertions are trivially true or never reach the code under test; mocks that hide the behaviour being claimed; IAM broader than the code needs; swallowed errors; plausible-but-wrong business logic (off-by-one pricing, wrong tenant key, inverted condition); validation present on one path but not another.
3. **Cross-file / architectural.** Duplicate implementations of the same function, modules that disagree about a field or unit, prompt schema vs parser drift, config keys read but never defined, code written against an imagined version of an existing module, unnecessary dependencies added to make one snippet run.
4. **External verification.** Does the package exist, is it the intended one (not a typosquat), how old/popular is it; does the SDK method and parameter exist in the pinned version; is the model id current and available in the region; is the API deprecated. Use `scripts/verify_packages.py --network` only if the user opts in (it sends package names only), or the provider's docs. **Without verification, report "UNVERIFIED", never "invalid".**

## Checks

**AIG-01 (P1; P0 when an unverified name is installed by a build or deploy pipeline that holds production credentials) Dependencies are real, intended and necessary.** Every added package was checked against the registry or the manifest history; unfamiliar names are UNVERIFIED leads, not defects. Unused or duplicate dependencies are removed.

**AIG-02 (P1) SDK calls, parameters and model ids match the pinned versions and current provider docs.** Look for methods that do not exist, removed parameters, retired or alias model ids, and framework imports from legacy paths. Verify against docs or the installed package before reporting.

**AIG-03 (P1; P0 when the stub sits on a security, payment or data-protection path) Placeholder and unfinished code is not on a release path.** Stubs, `TODO`/`FIXME`, hard-coded sample data and fake returns are read in context: a TODO in a comment is Low; a function that returns a constant where logic is required is a defect.

**AIG-04 (P1) Tests give real evidence.** Tests assert the behaviour they are named for, exercise the real code (not only mocks of it), include a failing case, and would fail if the logic broke. An assertion-free test is a lead until you have read what it does (it may rely on an exception, a snapshot or a framework check).

**AIG-05 (P0 for secrets; P1 otherwise) No secrets, real endpoints or credentials copied into code, examples, tests or notebooks.**

**AIG-06 (P1; P0 for wildcard actions and resources on production roles) Permissions match what the code needs.** Compare IaC and policy statements with the calls the code actually makes; generated policies tend to be broad.

**AIG-07 (P1) No incorrect assumptions about the existing architecture.** New code uses the project's existing auth, config, logging, error and data-access layers instead of reinventing them or bypassing them.

**AIG-08 (P2) No duplicate or dead implementations.** Two versions of the same helper, abandoned files, parallel code paths that drift apart.

**AIG-09 (P1) Error handling and input validation are present on every generated path,** not only the happy path shown in the prompt.

**AIG-10 (P1; P0 when output reaches a price, permission, deletion or external action) Business logic was read, not assumed correct.** Units, rounding, tenancy, ordering, idempotency and edge cases verified against the requirement.

## What not to do

- Do not call a package invalid because you do not recognise it.
- Do not treat every TODO as release-blocking, or every assert-free test as useless.
- Do not report "was written by AI" as a finding; report the concrete defect and its evidence.
