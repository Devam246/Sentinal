# Lesson 6 · Reviewing the trust boundary

## 1. Learning Objectives

Trace bytes to a typed command, distinguish syntactic validity from business validity, and classify a finding using reproducible evidence. Read the [threat model](../security.md) beside this lesson.

## 2. Problem Statement

A payment instruction needs one interpretation. A JSON object can contain the same name twice in its text. A reviewer might read the first amount while a dictionary retains the last. Once parsed, strict validation can see only the surviving value. Separately, Python recognizes some floating-point constants outside the JSON grammar. These differences matter when gateways, clients and services interpret instructions independently.

## 3. Computer Science Fundamentals

An HTTP request body is a sequence of bytes. The network can split it across reads independently of application fields. ASGI delivers chunks. A byte budget must count the aggregate even without Content-Length. UTF-8 decoding maps bytes to characters. JSON then resolves string escapes and builds lists of key-value pairs. A hash map represents a function from unique keys to values. Inserting an existing key overwrites its value. Comparing the pair count and map size detects any overwrite in expected linear time. The bounded temporary copy costs additional memory proportional to the body.

Authentication binds a request to an identity. Authorization restricts that identity's actions. Integrity requires that the action itself be unambiguous. None of these properties implies the other two.

## 4. System Design and Architecture

```mermaid
flowchart LR
    Client --> Correlation --> Bytes{Within limit?}
    Bytes -->|No| Large[413]
    Bytes -->|Yes| Parse{Unique JSON fields?}
    Parse -->|No| Invalid[400]
    Parse -->|Yes| Router --> Identity --> Policy --> Database
```

Only login, transfer and loan creation accept JSON bodies. Other routes have their own rules. Correlation wraps early errors. The database boundary uses bound values and restricted roles. A separate migration identity owns DDL. Even an authenticated client remains untrusted for ownership and role selection.

## 5. Architectural Decisions and Trade-offs

Rejecting duplicates removes dependence on first-wins versus last-wins semantics. A regex on raw bytes misses escaped names and nested scopes. A custom request framework would add maintenance cost. The existing bounded receiver can run a standard-library preflight and leave FastAPI model conversion intact. This parses twice. A high-volume service could profile a single shared decoder, provided dependency validation and errors remain equivalent. Failures keep a generic envelope to avoid reflecting credentials.

## 6. Codebase Walkthrough

In src/sentinel/main.py create_app installs InputBounds and correlate from api/middleware.py. Follow a loan POST with ambiguous amount fields. correlate creates a UUID and delegates. InputBounds.__call__ consumes request.stream, testing the cumulative length before appending each chunk. It checks JSON media type and invokes json.loads with object_pairs_hook=unique_fields and parse_constant=reject_constant.

```python
fields = dict(pairs)
if len(fields) != len(pairs):
    raise ValueError("Duplicate JSON member")
return fields
```

unique_fields receives decoded pairs for each object. The same name in different objects is independent. reject_constant raises ValueError on nonstandard constants. The surrounding parser catches ValueError and RecursionError. api/errors.py error_response maps 400 to MALFORMED_REQUEST with the server ID. correlate adds no-store and records only the route template if known, status, event and ID. There is no call to application/loans.py submit in this trace.

On an accepted body the replay closure returns the buffered bytes once. The strict LoanInput schema and api/financial.py intent_terms still validate types and money. api/identity.py principal_dependency calls application/access.py authenticate, which combines security/tokens.py verify with active database session checks. domain/access.py supplies role guards. These are independent controls.

## 7. Internals and Under-the-Hood Behavior

The JSON decoder calls the object hook before losing duplicate names, including equivalent Unicode escapes. Python's UnicodeDecodeError belongs to the ValueError family. A recursion limit failure is separate. Both are contained locally. A broad catch around the entire request would hide programming or database failures. Middleware returns a response through the ASGI send callable. Early errors can have a null route template because routing has not run.

## 8. Security Analysis

H1 is a medium integrity concern because ambiguous terms are plausible, though ownership controls remain. H2 is low because strict monetary strings already prevent non-finite postings. OWASP API4 motivates bounded work. ASVS V8.2.1 and V8.2.2 distinguish function and object access. Explicit SQLAlchemy predicates support V1.2.4. Neither source inspection nor a clean dependency advisory lookup proves the absence of vulnerabilities. Query length, host compromise, local secret files and privileged database logs remain separate concerns.

## 9. Testing and Debugging

tests/test_inputs.py test_ambiguous_json sends bytes through ASGITransport. A dictionary-based test could never represent repeated names. All four probes reached 401 before the change. After correction each yields 400, MALFORMED_REQUEST and no amount field. test_bounds_and_validation splits an oversized body across chunks. tests/test_foundation.py test_redacted_exception_and_log checks a synthetic marker in both response and logs. Host run passed 68 tests. Debug a mismatch by inspecting status, route template and request ID, never the raw credential payload. The ASGI tests do not measure proxy behavior.

## 10. Interview Preparation

### Fundamentals

1. **What is a trust boundary?** It separates components with different authority. Caller-controlled data must be checked before use. **Follow-up — Is an admin trusted for amount?** No, the locked loan supplies it.

2. **Why count bytes?** Memory and transport budgets concern encoded size. Unicode characters may use several bytes. **Follow-up — When should the counter run?** Before copying each chunk into the buffer.

3. **Why reject duplicates?** Consumers can choose different values and still parse successfully. **Follow-up — Why not rely on strict types?** Both candidate values can be valid strings.

4. **What does a hash map discard?** It stores one value per equal key, losing earlier assignments. **Follow-up — How does the hook help?** It receives all pairs before collapse.

5. **What is normalization?** It maps equivalent representations to a common value for comparison. **Follow-up — Which equivalence applies here?** JSON escapes decode before key equality.

6. **What is least privilege?** Give each component only needed operations to limit mistakes. **Follow-up — Who changes schema?** The separate migrator.

7. **Why bind SQL parameters?** The driver handles values separately from query grammar. **Follow-up — Can identifiers be bound similarly?** Use fixed identifiers or dedicated composition APIs.

8. **What is a safe error?** It describes an actionable category without sensitive inputs. **Follow-up — How is it investigated?** Use its server-generated request ID.

9. **What is resource exhaustion?** Work consumes a finite budget faster than it recovers. **Follow-up — Does limiting body bytes solve it?** No, time, connections and other inputs have separate budgets.

10. **Why scope assurance?** Controls are observable only under stated conditions. Unmeasured systems may behave differently. **Follow-up — What does a clean scan mean?** No matching known advisory in that lookup.

### Sentinel implementation

11. **Where is the size limit enforced?** InputBounds receives the stream before model parsing and returns 413 on overflow. **Follow-up — What if length is missing?** Actual chunks are counted.

12. **Why parse twice?** Preflight catches lexical ambiguity while framework parsing preserves existing typed dependencies. **Follow-up — What bounds its cost?** The 8192-byte cap limits input per request.

13. **Which functions map malformed constants?** reject_constant raises and InputBounds converts the local exception to 400. **Follow-up — Would a quoted constant pass money validation?** No, parse_cents permits decimal strings only.

14. **How is authorization separated?** principal_dependency resolves identity, then services apply role and ownership conditions. **Follow-up — Why filter by owner in SQL?** It minimizes unrelated data retrieval.

15. **Why independent login quotas?** Committing admission before hashing prevents later authentication failure from erasing attempts. **Follow-up — What bounds simultaneous hashing?** A two-slot semaphore per process.

### Engineering scenarios

16. **A test sends a dict with duplicate names. Why is it invalid?** Python collapses duplicates during construction so the wire request is different. **Follow-up — What should replace it?** Explicit encoded synthetic bytes.

17. **A proxy accepts a larger body. What matters?** The application still counts actual bytes. Proxy buffering could independently consume resources. **Follow-up — What else would you measure?** Peak memory and receive deadlines at both boundaries.

18. **A request returns 500 during authorization. Is that protection?** It indicates an internal failure. The intended denial path remains unverified. **Follow-up — How should a regression respond?** Fail on any unexpected status.

19. **A database audit insert fails. What should happen?** A transactional success must abort with its state changes. **Follow-up — What about denial logging?** Keep the denial and record a sanitized logging failure.

20. **A new release reports no advisories. Can you certify it?** No. The feed covers known package issues, while logic and configuration require separate evidence. **Follow-up — What would improve confidence?** Repeat locked scans and verify policy and transactional regressions.

## 11. Hands-on Exercises

1. Write a unit test comparing identical names in separate nested objects.
2. Split a multibyte body across chunks and predict the 8192-byte boundary.
3. Trace the request ID through an early 400 and a database 503.

## 12. Revision Notes

A parser converts representations. A schema constrains values. A policy grants actions. Check information before a lossy conversion, keep exception boundaries narrow and report measured impact separately from hypothetical escalation. In interviews explain why a dictionary fixture cannot test duplicate keys.

## 13. Further Reading

- [Python JSON decoding](https://docs.python.org/3.12/library/json.html)
- [JSON interoperability, RFC 8259 section 4](https://www.rfc-editor.org/rfc/rfc8259#section-4)
- [OWASP ASVS requirements](https://github.com/OWASP/ASVS/blob/master/5.0/docs_en/OWASP_Application_Security_Verification_Standard_5.0.0_en.xml)
