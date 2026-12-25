"""Assessment items from reviewed concept cards and the existing Gemini validator."""
import json
import random
import re
from sqlalchemy import select
from app.concept_catalog_v1 import SKILLS
from app.learning_catalog_v1 import PRACTICE
from app.services import learning
from app.services.ai.provider import build_company_provider
from app.services.ai.validation import GeneratedMCQItem, validate_generated_mcq
from app.services.coding_bank import problem
from app.roadmap_catalog_v1 import records

CARDS = """Excel|XLOOKUP|retrieve a matching price by SKU|SUM over {n} cells containing 2|2
SQL|GROUP BY|calculate a separate total per customer|COUNT(amount) over {x} rows with {n} null amounts|1
Joins|LEFT JOIN|preserve unmatched left rows|inner join of {n} left rows each with two matches|2
Subqueries|EXISTS|check whether a related row exists|outer filter EXISTS with {n} qualifying rows and {n} others|1
Window functions|ROW_NUMBER|assign consecutive unique positions within a group|maximum row number in one partition of {x} rows|2
Python|set|eliminate repeated hashable values|len([0,1] * {n})|2
NumPy|broadcasting|apply a compatible smaller array across a larger one|size of an array with shape ({n},2)|2
Pandas|dropna|remove rows with missing values|rows left after dropping {n} incomplete rows from {x} rows|1
Statistics|median|describe a typical value robustly despite outliers|median of 1, {n}, 1000|1
Probability|conditional probability|restrict the denominator to cases meeting a condition|expected wins in {x} fair coin bets with a win on heads|1
Data cleaning|deduplication|retain one row per repeated key|unique keys in {n} pairs of identical records with distinct keys across pairs|1
Data visualization|line chart|show change in a continuous measure over time|points in two complete series of {n} dates each|2
Power BI|DAX measure|recalculate a metric under slicer filters|SUM of {n} visible values of 2|2
Business understanding|conversion rate|express successes relative to eligible opportunities|conversions from {x} leads at fifty percent conversion|1
Requirements gathering|acceptance criteria|define observable conditions for accepting a story|passing checks if {n} of {x} checks fail|1
Process mapping|bottleneck|locate the stage limiting throughput|minutes for two sequential steps of {n} minutes each|2
Machine learning|holdout set|estimate generalization on previously unseen examples|training rows after holding out half of {x} rows|1
Scikit-learn|Pipeline|fit transformations within each cross-validation fold|fits for two settings across {n} folds without refit|2
Deep learning|early stopping|stop training when validation loss stops improving|parameters in a bias-free dense layer from {n} inputs to two outputs|2
NLP|tokenization|split text into units for a model|whitespace tokens in {n} copies of 'red blue' separated by spaces|2
LLMs|temperature|adjust the sharpness of the sampling distribution|total generated tokens for {n} replies of two tokens each|2
RAG|retrieval|select supporting passages before generation|distinct passages in two disjoint top-{n} lists|2
AI evaluation|precision|measure the fraction of positive predictions that are correct|true positives among {x} positive predictions with {n} false positives|1
ETL|upsert|insert new keys and update existing ones on replay|rows after replaying the same {n} unique keys twice into an empty keyed table via upsert|1
Data modeling|foreign key|enforce references to an existing parent record|children for {n} parents with two distinct children each|2
Spark|repartition|redistribute records across a new number of partitions|records in {n} partitions of two records each|2
Airflow|task dependency|ensure an upstream task succeeds before its downstream task runs|total task executions if {n} tasks each retry once and succeed|2
Git|rebase|replay a branch on top of a new base|commits after squashing {n} disjoint pairs into one commit per pair|1
Java|interface|define a contract for multiple implementing classes|value of new int[{x}].length|2
C++|unique_ptr|express exclusive ownership with automatic cleanup|size after pushing two values in each of {n} iterations into an empty vector|2
Algorithms|binary search|halve a sorted search interval at each step|elements remaining after discarding exactly half of {x} elements|1
Testing|regression test|catch a previously fixed bug returning|successful checks out of {x} when {n} fail|1
REST API|pagination|bound the number of results returned per request|pages for {x} records at two per page|1
FastAPI|Pydantic model|validate a structured request body|accepted requests out of {x} when {n} fail validation|1
PostgreSQL|EXPLAIN|inspect the planned database operations|rows returned by LIMIT {n} on {x} matching rows|1
System design|replication|keep redundant copies of a dataset on separate nodes|total copies when {n} shards each have two copies including primary|2
HTML|label|associate descriptive text with a form control|input elements in {n} forms with two inputs each|2
CSS|media query|apply a style only at specified viewport widths|content width in pixels of a content-box element with width {x}px and padding 1px|2
JavaScript|Promise|represent eventual completion of an asynchronous operation|[...Array({x})].length|2
TypeScript|type guard|narrow a union using a runtime check|length of a string array of {x} elements|2
React|useState|retain a local value across renders and schedule updates|rendered list items if {n} of {x} entries are filtered out before mapping one item per entry|1
Node.js|event loop|schedule callbacks without a dedicated thread per request|successful requests if {n} of {x} requests fail|1
Linux|chmod|change file permission bits|wc -l count for {x} newline characters|2
Networking|DNS|resolve a host name to an IP address|round trips in {n} sequential exchanges of two round trips each|2
Docker|volume|retain stored data beyond a container lifetime|running containers if {n} of {x} running containers stop without restart|1
Kubernetes|Deployment|manage replica counts and rolling pod updates|additional pods needed for {x} desired and {n} existing healthy pods|1
CI/CD|rollback|restore a previous release after a failed deployment|job executions for {n} builds of two jobs each|2
AWS|IAM policy|limit an identity to explicitly authorized cloud actions|instance hours for two instances running {n} hours each|2
Terraform|plan|preview infrastructure changes without applying them|resources after adding {n} new resources to {n} existing ones|2
Monitoring|alert threshold|trigger a notification when a metric crosses a limit|breaches when {n} of {x} observations exceed a strict upper limit|1
Quantitative reasoning|weighted mean|combine group averages while accounting for group sizes|mean of 0 and {x}|1
Portfolio project|README|document how a reviewer can reproduce a project|successful reproductions if half of {x} runs fail|1
Interview preparation|STAR|structure a story around situation, task, action and result|minutes for {n} answers of two minutes each|2"""
EXERCISES = """Excel|Create a mini sheet with {n} units at 3 each and {x} units at 2 each. Use SUMPRODUCT to calculate revenue.|7|Multiply each quantity by its price and add the products.
SQL|Create two groups of {n} rows priced 3 and {x} rows priced 2. Sum price per group. Return the larger subtotal.|4|The subtotals are three and four times the base count.
Joins|Construct two customer IDs. The first has {n} orders and three tags, the second has {x} orders and one tag. Join orders and tags by customer. Count rows.|5|Multiply the independent matches per customer and add the results.
Subqueries|Create three purchase amounts {n}, {x} and {z}. Use a subquery to return the total strictly above the average.|3|Only the largest amount exceeds the middle value.
Window functions|Make an ordered series {n}, {x}, {z}. Compute a rolling sum over the current and previous row. Report the final sum.|5|The last frame includes the second and third entries.
NumPy|Create vectors [{n}, {x}] and [2, 3]. Find their dot product.|8|Sum the two elementwise products.
Pandas|Create a frame with keys A,B,A and values {n},{x},{z}. Group and sum. Report A.|4|Sum the first and last values.
Statistics|Compute the range of a sample containing {n}, {x}, {z}, {w}.|3|Subtract the smallest observation from the largest.
Probability|Draw a tree of two independent fair coin flips. Out of {w} trials, how many are expected to show two heads?|1|One of four equally likely outcomes has two heads.
Data cleaning|Audit {w} rows. Remove {n} missing rows and {x} additional duplicate rows. Count retained rows.|1|The exclusions do not overlap.
Data visualization|Plot points ({n}, {x}) and ({x}, {w}). Report the vertical increase.|2|Subtract the first y value from the second.
Power BI|Create a table with North sales of {n} and {z} and South sales of {x}. Filter to North. Return SUM of sales.|4|The region filter excludes South.
Business understanding|A funnel has {w} entries and {n} completions. Calculate the count of abandoned journeys.|3|Subtract completed journeys from entries.
Requirements gathering|Write the boundary rule for accepting quantities from {n} to {z} inclusive. Sum the accepted values among 0, {n}, {x}, {z}, {w}.|6|Both boundaries and the middle value qualify.
Process mapping|Draw two parallel tasks lasting {n} and {z} minutes, then a dependent {x} minute review. Calculate the earliest finish in minutes.|5|Wait for the longer branch before adding review time.
Machine learning|Split {w} examples into train, validation and test with {n} each for validation and test. How many training rows remain?|2|Both held-out sets must be excluded.
Scikit-learn|Plan a grid with {n} choices of depth and three choices of criterion. Calculate fits across two folds without a final refit.|6|Multiply the parameter combinations by folds.
Deep learning|Design a dense layer with two inputs, {n} outputs and one bias per output. Count trainable parameters.|3|Each output has two weights and one bias.
NLP|Construct a confusion matrix with {z} true positives and {n} false negatives. Count actual positives.|4|Both detected and missed positives belong to the actual class.
LLMs|Budget a comparison of three prompts over {n} examples using two generations per prompt and example. Count generations.|6|Multiply variants by examples by repeats.
RAG|Combine two retrieved lists of {x} passages each with {n} shared passages. Deduplicate by ID and count unique passages.|3|Remove the overlap once.
AI evaluation|Build a rubric tally for {w} answers. Of these {n} are irrelevant and {x} unsupported with {n} overlapping. Count answers passing both checks.|2|Subtract the union of failures from all answers.
ETL|Start with {z} keys. Merge a batch of {x} distinct keys including {n} updates. Count keys after replaying the batch twice.|4|An idempotent replay adds only the previously unseen keys once.
Data modeling|Normalize {z} orders from {n} customers into orders and customers tables. Count total rows across both.|4|Store one customer row per customer and one order row per order.
Spark|Plan a shuffle of {w} records into four exactly equal partitions. How many records per partition?|1|Divide the record count by four.
Airflow|Sketch a DAG with {n} minute setup, two parallel tasks of {x} and {z} minutes, then {n} minute cleanup. Compute elapsed minutes.|5|Add setup, the longest branch and cleanup.
Git|Sketch a fork with {n} shared commits and independent branches adding {x} and {z} commits. Count distinct commits reachable from either tip.|6|Count the shared prefix once.
Testing|Design a test matrix of {n} inputs on three browsers with two permission levels. Count combinations.|6|Take the Cartesian product.
REST API|Plan pagination for {w} records. After consuming one page of {n} records, how many remain?|3|Subtract the first page from the total.
FastAPI|Set an inclusive body limit of {x}. Sum values accepted from {n}, {x}, {z} with no other restrictions.|3|Only the largest value exceeds the limit.
PostgreSQL|Audit an execution plan where an inner scan returns {n} rows per loop across three loops. Count emitted rows.|3|Multiply average rows by loop count.
System design|Size three replicas of {x} GB each plus one {n} GB backup. Report total GB.|7|Add all replicas and the backup.
HTML|Sketch {n} repeated form sections, each with three named text controls. Count distinct names required if each must be unique.|3|Each control needs its own name.
CSS|Build a content-box element with width {x}px, left and right padding {n}px each and no border. Report outer width in pixels.|4|Add padding on both sides.
JavaScript|Filter [{n}, {x}, {z}, {w}] to values strictly above {x}. Reduce to a sum.|7|Only the last two elements survive.
TypeScript|Apply a number type guard to [{n}, '2', {z}, null]. Sum the retained values.|4|Strings and null are excluded.
React|Trace a counter starting at {n}. Queue three functional updates adding {n} each. Report final state.|4|Each updater reads the previous pending value.
Node.js|Size a worker queue with {w} tasks. Three workers each finish {n} tasks. Count pending tasks.|1|Subtract all completed work.
Linux|Create a permissions matrix with {n} files per directory and three directories. Count files affected by a recursive change excluding directories.|3|Multiply files per directory by directories.
Networking|Trace a connection with one {n} ms DNS lookup and two round trips of {x} ms each. Ignore transfer time. Report latency in ms.|5|Add the lookup and both round trips.
Docker|Plan memory for three containers capped at {x} MB each plus {n} MB overhead. Report the maximum total MB.|7|Add the three caps and overhead.
Kubernetes|Plan a rollout for {z} replicas with maxSurge set to {n} pods. Count the maximum non-terminating pods.|4|Add the surge allowance to desired replicas.
CI/CD|Model a pipeline with {n} minute checkout, {x} minute tests and {z} minute deploy in sequence. Report minutes.|6|All stages are sequential.
AWS|Estimate cost for {n} instances running two hours at three credits per instance hour. Report credits.|6|Multiply instances by hours by rate.
Terraform|Review a plan starting with {w} resources. Destroy {x}, add {n}, update one in place. Count resources after apply.|3|In-place changes leave the count unchanged.
Monitoring|Audit {w} events. Group every two events into one alert and silence {n} alerts. Count remaining alerts.|1|Halve the event count before subtracting silenced alerts.
Quantitative reasoning|Divide {w} tokens in a 1 to 3 ratio. Report the larger share.|3|The larger share is three quarters of the whole.
Portfolio project|Plan a reproducibility matrix with {n} datasets and three environments. Include two runs per combination. Count runs.|6|Multiply the independent dimensions.
Interview preparation|Plan a STAR answer with {n} seconds each for situation and task, {z} for action and {x} for result. Report total seconds.|7|Sum the four time allocations."""
LABS = {k:v for k,*v in (line.split("|") for line in EXERCISES.splitlines())}
BANK = {k:v for k,*v in (line.split("|") for line in CARDS.splitlines())}
OBJECTIVES = {r["name"]:r["objective"] for r in records()[1]}
LEVELS = {"Beginner":"easy", "Intermediate":"medium", "Advanced":"hard"}
CODE = {"Python","Java","C++","Algorithms"}
rng = random.SystemRandom()


def challenge(level, seed):
    depth = list(LEVELS).index(level)
    limit = 2 + seed % 97
    def expected(xs):
        if depth==0:
            return sum(x for x in xs if x>=limit)
        if depth==1:
            return len({x for x in xs if x>=limit})
        last = {0:0}
        total = best = 0
        for i,x in enumerate(xs,1):
            total += x
            best = max(best,i-last.get(total-limit,i))
            last.setdefault(total,i)
        return best
    data = [[1,limit,limit+1,limit], [1,-2], [limit], [0,limit,0], [-1,limit+1,2,-2],
            [limit-1,1,limit,limit], [limit+1,limit+1,limit+1]]
    p = problem("Signal filter", "arrays", LEVELS[level], [
        f"Sum all values greater than or equal to {limit}.",
        f"Count distinct values greater than or equal to {limit}.",
        f"Find the length of the longest contiguous subarray with sum {limit}."][depth],
        ("One line of space-separated integers.", "1 to 10000 integers between -10000 and 10000."),
        "Print one integer. Print 0 when there is no match.",
        *((" ".join(map(str,xs)),expected(xs)) for xs in data))
    p["reference"] = "xs = list(map(int, input().split()))\n" + [
        f"print(sum(x for x in xs if x >= {limit}))",
        f"print(len({{x for x in xs if x >= {limit}}}))",
        f"""first = {{0: 0}}
total = best = 0
for i, x in enumerate(xs, 1):
    total += x
    if total - {limit} in first:
        best = max(best, i - first[total - {limit}])
    first.setdefault(total, i)
print(best)"""][depth]
    return p


def fallback(name, level, seed):
    generic = name not in BANK
    subject = "Testing" if generic else name
    term, action, pattern, factor = BANK[subject]
    depth = list(LEVELS).index(level)
    n = 3 + seed%91
    other = rng.sample([v for k,v in BANK.items() if k!=subject], 3)
    def choice(kind, prompt, answer, alternatives, explanation):
        choices = [answer,*alternatives]
        rng.shuffle(choices)
        item = GeneratedMCQItem(question_text=prompt,options=choices,correct_index=choices.index(answer),
                                explanation=explanation,difficulty=LEVELS[level],topic=subject)
        return dict(kind=kind,prompt=prompt,options=choices,key=item.correct_index,
                    explanation=item.explanation,concept=term)
    explanation = f"Use {term} to {action}."
    concept = choice("Concept",f"In {subject}, what is the main purpose of {term}?",action,
                     [v[1] for v in other],explanation)
    if seed%2:
        concept = choice("Concept",f"Which technique helps you {action}?",term,
                         [v[0] for v in other],explanation)
    # A separate decision about validation, independent of the concept key.
    goal = OBJECTIVES[subject]
    scenarios = [
        ("A reviewer must check whether the outcome is correct.", "Compare a known example with its expected result",
         ["Check formatting only","Count steps without inspecting results","Rely on a successful exit alone"],
         "A known expected result gives the reviewer an independent check."),
        ("A normal case works but rare inputs produce complaints.", "Reproduce a failing boundary case and add a regression check",
         ["Repeat only the normal case","Remove the rare inputs silently","Increase the output precision without checking the inputs"],
         "Reproducing a specific failure makes the fix testable."),
        ("Two versions disagree after a change. Which comparison isolates its effect?",
         "Hold the inputs and environment fixed and vary only the change",
         ["Use different samples and different criteria","Compare only the newer output","Change all parameters together"],
         "A controlled comparison isolates one variable at a time.")]
    text, correct, wrong, why = scenarios[(seed+depth)%3]
    scenario = choice("Scenario",goal+". "+text+" Choose the best next step.",correct,wrong,why)
    scenario["concept"]="Validation strategy"
    def numeric(kind,count,blocks):
        base = pattern.format(n=count,x=2*count)
        total = count*int(factor)
        prompt = f"Predict the numeric result: {base}."
        if blocks>1:
            prompt += f" Run this independently {blocks} times and add the results."
        return dict(kind=kind,prompt=prompt,concept=subject+" calculations",key=total*blocks,
                    explanation=f"For {base}, one run gives {total}. {blocks} run(s) give {total*blocks}.")
    items = [concept,scenario,numeric("Output",n,depth+1)]
    if name in CODE:
        p = challenge(level,seed)
        items.append(dict(kind="Coding",prompt=p["description"],problem=p,concept="Array processing",
                          explanation=["Filter at the inclusive threshold and sum the matches.",
                            "Insert qualifying values into a set and return its size.",
                            "Store the earliest index for each prefix sum. Look up current sum minus target at every position."][depth]))
    else:
        template, multiplier, reasoning = LABS[subject]
        prompt = template.format(n=n,x=2*n,z=3*n,w=4*n)
        value = int(multiplier)*n
        detail = f"{reasoning} This gives {value}."
        if depth:
            prompt += " Repeat independently with every supplied input unchanged and add both results."
            value *= 2
            detail += f" The two runs total {value}."
        if depth==2:
            prompt += f" Report the amount by which the total exceeds a baseline of {n}."
            value -= n
            detail += f" Subtract {n} to obtain {value}."
        items.append(dict(kind="Practical",prompt=prompt,key=value,concept=subject+" application",
                          explanation=detail))
    return items


def generate(db,name,settings,level,minutes,session=None,seen=()):
    """Up to three validated AI questions as [concept, scenario, output], None where rejected."""
    found,context = [None]*3,[]
    seen = list(seen)
    try:
        links,resources = learning.links,learning.resources
        rows = [dict(r) for r in db.execute(select(resources).where(
            resources.c.key.in_(select(links.c.resource).where(links.c.topic==name)) |
            resources.c.key.in_(list(PRACTICE))).order_by(resources.c.key)).mappings()]
        objective = OBJECTIVES[name]
        learning.rank(rows,settings,name,minutes,objective)
        context = [r["title"] for r in rows[:3]]
        practice = [PRACTICE[r["key"]][3].format(topic=name,target=objective)
                    for r in rows if r["key"] in PRACTICE][:2]
        payload = dict(topic=name,objective=objective,level=level,format=settings["format"],
                       session=session,resource_titles=context,practice=practice,
                       concept=BANK[name][:2],concepts=[c["name"] for c in SKILLS[name]],avoid=seen[:9])
        provider = build_company_provider()
        try:
            data = provider.generate_json([{"role":"system","content":
                'Write a fresh, precise topic assessment at the requested difficulty. Ground it in the objective and practice. '
                'Return JSON {"items":[...]} in this order: conceptual, concrete workplace scenario, deterministic output prediction. '
                'Each has question_text, options (four distinct strings), correct_index (0-based), explanation and concept '
                '(copy exactly one name from the supplied concepts list). '
                'No links, hints, marked answers or solution text in questions. Do not claim to have read external pages.'},
                {"role":"user","content":json.dumps(payload)}],temperature=.35,max_tokens=1800)
        finally:
            provider.close()
        for i,raw in enumerate(data["items"][:3]):
            if not isinstance(raw,dict) or type(raw.get("correct_index")) is not int:
                continue
            valid = validate_generated_mcq(dict(raw,topic=name,difficulty=LEVELS[level]),
                                           existing_normalized_texts=[x.lower() for x in seen])
            q = valid.validated_item
            if not valid.is_valid or not q or len(q.options)!=4 or q.question_text.lower() in {s.lower() for s in seen}:
                continue
            if re.search(r"https?://|correct answer|answer\s*[:=]|[\u2705\u2714]", " ".join([q.question_text,*q.options]),re.I):
                continue
            found[i] = dict(kind=("Concept","Scenario","Output")[i],prompt=q.question_text,options=q.options,key=q.correct_index,
                            explanation=q.explanation,concept=str(raw.get("concept") or name)[:80])
            seen.append(q.question_text)
    except Exception:
        pass  # Keep validated local questions. Never log candidate or provider data.
    return found,context


def create(db,topic,plan,task,level,history):
    name = topic.skill
    settings = plan.snapshot["goal"]
    seed = len(history)
    items = fallback(name,level,seed)
    paper = dict(items=items, generated=0, general=name not in BANK, sources=[])
    if not settings["ai"] or name not in BANK:
        return paper
    seen = [q["prompt"] for h in history for q in h.paper["items"][:3]]
    found,paper["sources"] = generate(db,name,settings,level,task.minutes if task else int(settings["hours"]*60),
                                      task.step+1 if task else None,seen)
    for i,q in enumerate(found):
        if q:
            items[i] = q
            paper["generated"] += 1
    return paper
