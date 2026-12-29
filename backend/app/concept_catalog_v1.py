"""Reviewed concept tags for the 53 roadmap skills. Seed input for migration 0034.

Each line is
    name;alias;alias | what it is for | situation | best next step | requires

`requires` holds 1-based positions of sibling concepts that should come first.
The text doubles as the source of the local question bank, so siblings must have
clearly different purposes and fixes. Difficulty labels derived from it are
editorial. They have not been calibrated on candidate answers.
"""
import re

CONCEPTS = """
# Excel
Lookup formulas;XLOOKUP;VLOOKUP;INDEX MATCH|retrieve a matching value from another table by key|A price column shows errors because some SKUs are absent from the price list.|Look up by exact key and supply an explicit not-found result|
Aggregation formulas;SUMPRODUCT;SUMIFS;SUM|total values across ranges, optionally by condition|Revenue must be computed from separate quantity and price columns.|Multiply the paired ranges row by row and add the products|
Pivot tables;PivotTable|summarize detailed rows by categories interactively|A manager wants the same sales list broken down by region and month in several ways.|Group the source rows by fields in a summary layout and swap dimensions|2
Cell references;absolute reference;relative reference|control which addresses shift when a formula is copied|A tax formula works in the first row but points to empty cells after filling down.|Lock the address of the shared rate before copying the formula|
# SQL
SELECT and filtering;SELECT;WHERE;SELECT queries;filtering|choose columns and keep only rows that match a condition|A report on active customers also lists closed accounts.|Restrict individual rows with a condition before any summarizing|
Aggregation;COUNT;SUM;AVG;aggregate functions|collapse many rows into one summary value|Finance needs one total and one average for the whole orders table.|Apply summary functions over the full set of rows|1
GROUP BY;grouping|calculate a separate summary for each category|One overall total is returned but a total per customer is needed.|Partition rows by the customer key before summarizing|2
HAVING;filtering groups|keep only categories whose summary meets a condition|You need the customers whose total spend exceeds 1000.|Filter after summarizing using the computed total|3
NULL handling;NULL;COALESCE;IS NULL|treat unknown values deliberately in comparisons and summaries|Rows with an unknown discount vanish when comparing discount with zero.|Test explicitly for missing values or substitute a default|1
Sorting and limits;ORDER BY;LIMIT;sorting|return rows in a defined sequence and cap how many come back|A top five list changes between runs of the same query.|Specify a deterministic sort including a tie-breaker, then cap the rows|1
# Joins
INNER JOIN;inner join|combine rows only where both tables have a match|Only customers who have placed an order should appear next to their orders.|Match on the key and drop rows without a partner|
LEFT JOIN;outer join;LEFT OUTER JOIN|preserve unmatched left rows|Customers without orders disappear from a list meant to show every customer.|Keep every customer row and allow missing order columns|1
Join cardinality;fan-out;duplicate rows;one-to-many|predict how many rows result from matching keys|Sales totals double after adding a table with two payments per order.|Check matches per key and aggregate the many side before combining|1
Self and anti joins;anti join;self join|relate a table to itself or find rows with no partner|You need products that have never been ordered.|Combine with the orders table, then retain only rows lacking a match|2
# Subqueries
Scalar subqueries;scalar subquery|compute a single value for use inside another query|Each purchase must be compared with the overall average purchase.|Compute one value in an inner query and compare every row with it|
EXISTS;semi join;NOT EXISTS|check whether a related row exists|You want customers with at least one refund, listed once each.|Test for the presence of a related row without returning its columns|
Correlated subqueries;correlated subquery|evaluate an inner query using values of the current outer row|Each employee must be compared with the average of their own department.|Reference the outer row's department inside the inner query|1
Common table expressions;CTE;WITH|name an intermediate result to make a query readable|A report nests four levels of inner queries and nobody can review it.|Split the logic into named steps placed before the main query|1
# Window functions
Ranking functions;ROW_NUMBER;RANK;DENSE_RANK|assign positions to rows within a group|You need the latest order for each customer with all its columns.|Number rows per customer by date descending and keep the first|2
PARTITION BY;partitioning|restart a calculation for each group while keeping every row|A running total continues from one region into the next.|Reset the calculation at each region boundary|
Window frames;ROWS BETWEEN;rolling sum;running total;frame|limit a calculation to nearby rows in order|A three-day average is actually averaging the entire history.|Define how many preceding rows each result may include|2
LAG and LEAD;LAG;LEAD|read a value from an earlier or later row|Month-over-month change is needed next to each month's sales.|Fetch the prior row's value in date order and subtract|2
# Python
Lists and sequences;list;lists;slicing;sequence|store ordered items that can be indexed and changed|You must keep readings in arrival order and update the third one.|Hold the items in an ordered mutable collection and assign by position|
Sets and dictionaries;set;dict;dictionary;hashing|eliminate repeated hashable values or look items up by key|Checking membership in a list of a million IDs is slow.|Use a hash-based collection for constant-time average lookups|1
Loops and iteration;loop;for loop;comprehension;iteration|process each element of a sequence in turn|Every value above a threshold must be added to a total.|Visit each element once, test it and accumulate the result|1
Functions and scope;function;scope;mutable default argument|package reusable logic with parameters and a return value|Results leak between calls because a default list keeps growing.|Default to None and create a new object inside the body|
Exceptions and testing;exception;try except;error handling;pytest|handle failures explicitly and check expected behaviour|A script stops halfway when one input file is missing.|Catch the specific failure, report it and continue with the rest|4
# NumPy
Array shape;shape;reshape;ndarray|describe the size of each dimension of an array|A matrix product fails because dimensions do not align.|Inspect each dimension and rearrange before multiplying|
Broadcasting;broadcast|apply a compatible smaller array across a larger one|A column mean must be subtracted from every row without a loop.|Rely on compatible trailing dimensions to stretch the smaller array|1
Vectorized operations;vectorization;dot product;ufunc|compute on whole arrays without Python loops|Multiplying a million pairs in a loop takes seconds.|Replace the element-by-element loop with a whole-array expression|1
Boolean masking;mask;boolean indexing|select elements that satisfy a condition|Only the positive readings should enter the average.|Index the array with a condition of the same length|
# Pandas
Missing values;dropna;fillna;NaN|remove or fill rows with absent entries|A model rejects a frame because several ages are absent.|Decide per column whether to drop or impute the gaps|
Group and aggregate;groupby;aggregation|summarize a data frame by one or more keys|Average order value is needed per country.|Split rows by country, compute the average and combine|
Merging frames;merge;join;concat|combine two data frames on shared keys|Customer names live in another frame from the orders.|Match both frames on the customer key and verify the row count|
Selection with loc and iloc;loc;iloc;indexing|address rows and columns by label or position|Editing a filtered copy leaves the original frame unchanged.|Assign through a single label-based selection on the original|
# Statistics
Central tendency;median;mean;mode|describe a typical value, robustly if outliers exist|One huge salary makes the typical pay look far too high.|Report the middle ordered value instead of the arithmetic average|
Spread;range;variance;standard deviation;interquartile range|quantify how far observations vary|Two classes share an average but one has far more extreme marks.|Compare dispersion alongside the average|1
Sampling and confidence intervals;confidence interval;sampling;standard error|express uncertainty about an estimate from a subset|A poll of 50 people is reported as an exact share of the city.|Attach an interval that reflects the number of people asked|2
Hypothesis testing;p-value;significance;A/B test|judge whether an observed difference could be chance|A new page converts slightly better after one day.|State a null in advance, collect the planned data and then test it|3
# Probability
Conditional probability;Bayes;Bayes theorem|restrict the denominator to cases meeting a condition|You need the chance of illness given that a test came back positive.|Use only the positive tests as the reference group|2
Independence;independent events|multiply chances of events that do not affect one another|Two fair coins are flipped and both must show heads.|Multiply the two separate chances|
Expected value;expectation|find the long-run average of a random outcome|A game pays different prizes and you need its average payout.|Weight each payout by its chance and add them|
Distributions;binomial;normal distribution|describe how likely each possible outcome is|You need the chance of exactly three defects in ten items.|Choose a model for the count of successes and evaluate it at three|2
# Data cleaning
Deduplication;duplicates|retain one row per repeated key|The same customer appears three times after two systems were combined.|Define the identifying key and a rule for which row survives|
Missing data audit;missing values;imputation|measure and explain absent entries before acting|Income is blank for a fifth of rows and may not be blank at random.|Profile the gaps by segment before choosing to drop or fill|
Type and format standardization;data types;parsing dates;standardization|convert values into one consistent representation|Dates appear as 03/04 and 2024-04-03 in the same column.|Parse every entry to one unambiguous representation and flag failures|
Outlier handling;outlier|investigate implausible extreme values|A recorded age of 999 distorts the average.|Trace the extreme entry to its source before correcting or excluding it|2
# Data visualization
Chart selection;bar chart;chart choice|match the form of a graphic to the comparison being made|Sales of eight stores must be compared at one moment.|Use aligned lengths on a common baseline, sorted by value|
Trend charts;line chart|show change in a continuous measure over time|Two years of daily visits must be read for seasonality.|Connect ordered observations along a time axis|1
Axis scaling;scale;axis;truncated axis|represent magnitude honestly along the axes|A two percent change looks like a collapse on a bar graphic.|Start the length-encoded axis at zero and label the units|1
Visual clutter;annotation;labels;accessibility|direct attention to the message and remove distraction|Nine colours and gridlines hide the single important series.|Mute the context, highlight one series and label it directly|1
# Power BI
DAX measures;DAX measure;measure;DAX|recalculate a metric under slicer filters|A margin ratio is wrong at the total row because row ratios were added.|Define a calculation evaluated in the current selection|
Filter context;CALCULATE;slicer|determine which rows a calculation sees|A total ignores the region selected on the page.|Trace which selections reach the table and modify them explicitly|1
Data model relationships;relationship;star schema;model|connect fact and dimension tables for correct propagation|Selecting a product category does not change the sales visual.|Link the dimension to the fact table with a one-to-many key|
Power Query;transform;M|prepare and reshape source data before loading|Each refresh requires manually deleting three header rows.|Record the preparation steps so that every refresh repeats them|
# Business understanding
Conversion rate;conversion|express successes relative to eligible opportunities|Two campaigns have different audience sizes and different sales counts.|Divide each campaign's sales by its own eligible audience|2
KPI definition;KPI;metric|choose a measurable indicator tied to an objective|A team says support has improved but nobody agrees how to tell.|Agree one measurable indicator, its owner and its target|
Funnel analysis;funnel;drop-off|locate the step where users abandon a journey|Sign-ups are healthy but few people reach payment.|Compare counts between consecutive steps to find the largest loss|1
Stakeholder questions;problem framing;stakeholder|translate a vague request into a decision to support|A director asks for all the data about customers.|Ask which decision the analysis will change and by when|
# Requirements gathering
Acceptance criteria;acceptance test|define observable conditions for accepting a story|Developer and client disagree on whether search is finished.|Write testable conditions for done before building starts|2
User stories;user story|capture who needs something and why|A ticket says only: add export.|Record the role, the need and the benefit behind the request|
Boundary rules;edge cases;boundary|state exactly which limits are included or excluded|Orders of exactly 100 are sometimes given the discount and sometimes not.|Specify whether the limit itself qualifies and give examples|1
Prioritization;MoSCoW;scope|decide what must ship first when capacity is limited|Twenty requests compete for one two-week sprint.|Rank by value and effort and agree what will be left out|2
# Process mapping
Bottleneck analysis;bottleneck;throughput|locate the stage limiting throughput|Work piles up before one approval desk while later staff wait.|Measure queue and capacity per stage and relieve the slowest|3
Parallel and dependent steps;critical path;dependency;parallel tasks|find which activities can overlap and which must wait|Total duration is estimated by adding tasks that run at the same time.|Take the longest concurrent branch before adding what follows|3
Current-state map;as-is process;flowchart;process map|document how work actually happens today|A redesign begins from the official manual that nobody follows.|Observe and draw the real steps with the people who do them|
Cycle and lead time;lead time;cycle time|separate active work from total elapsed time|A form takes ten minutes to handle but a week to come back.|Record both touch time and waiting time for each step|3
# Machine learning
Holdout evaluation;holdout set;train test split;holdout|estimate generalization on previously unseen examples|A model scores 99 percent on the rows it was fitted on.|Score it on rows that were reserved before fitting|
Data leakage;leakage;target leakage|prevent information unavailable at prediction time from entering training|A churn model relies on a field filled in after the customer left.|Remove inputs recorded after the prediction moment|1
Overfitting and regularization;overfitting;regularization;bias variance|control a model that memorizes noise|Training error keeps falling while validation error rises.|Simplify the model or penalize its complexity|1
Evaluation metrics;recall;ROC-AUC;F1;metrics|measure errors in a way that fits the class balance and cost|A fraud model reaches 99 percent accuracy by never flagging anything.|Report results on the rare class, such as how many cases are caught|1
# Scikit-learn
Pipelines;Pipeline|fit transformations within each cross-validation fold|A scaler was fitted on all rows before the folds were made.|Chain preprocessing and estimator so both refit inside every fold|
Cross-validation;k-fold;KFold|average performance over several train and test partitions|A single small test split gives a different answer on every seed.|Rotate the held-out part and average the scores|
Hyperparameter search;GridSearchCV;grid search|compare settings systematically|Depth was chosen by trying values until one looked good.|List candidate values and score every combination the same way|2
Feature encoding;OneHotEncoder;ColumnTransformer;encoding|turn categorical columns into numeric inputs|An estimator refuses a column that contains city names.|Convert each category to indicator columns, handling unseen values|1
# Deep learning
Early stopping;validation loss|stop training when validation loss stops improving|Validation loss reached its minimum ten epochs ago and is climbing.|Restore the weights from the best epoch and end training|3
Layer parameters;dense layer;weights and biases;parameters|count the trainable weights and biases of a model|You must estimate memory for a network before building it.|Multiply inputs by outputs per layer and add the biases|
Gradient descent;learning rate;backpropagation;optimizer|adjust weights in the direction that lowers the loss|The loss jumps between huge values from step to step.|Lower the step size and confirm that the loss decreases|2
Dropout and augmentation;dropout;data augmentation|make a network robust by randomly altering units or inputs|A large network memorizes a small image set.|Randomly perturb activations or inputs during training only|3
# NLP
Tokenization;tokens;subword|split text into units for a model|A model has never seen the word 'unfollowable'.|Break rare words into known smaller units|
Text representation;embedding;TF-IDF;bag of words;embeddings|turn text into numeric vectors|Two reviews with the same meaning but different words look unrelated.|Use dense vectors in which similar meanings lie close together|1
Classification evaluation;confusion matrix;recall;precision and recall|analyse which categories of text are predicted wrongly|Overall accuracy is high but complaints are often missed.|Tabulate predicted against actual labels and inspect the missed class|
Text normalization;stemming;lemmatization;stop words;preprocessing|reduce superficial variation between words|'Run', 'runs' and 'RUN' are counted as unrelated terms.|Map case and inflected forms to a common base form|1
# LLMs
Sampling temperature;temperature;top-p;sampling|adjust the sharpness of the sampling distribution|An extraction prompt returns a different format on every call.|Reduce randomness in how the next token is drawn|
Token budgeting;context window;tokens;context length|keep input and output within the size and cost limit|Long documents are cut off before the instruction is read.|Measure the length and trim or split the input to fit|
Prompt design;prompt engineering;few-shot;prompting|specify task, constraints and examples clearly|Answers are correct but ignore the required JSON fields.|State the exact output schema and show one worked example|
Hallucination control;hallucination;grounding|reduce confident statements without support|The assistant cites a policy that does not exist.|Supply sources, require citations and allow it to say it does not know|3
# RAG
Retrieval;vector search;similarity search;top-k|select supporting passages before generation|The answer sits in the handbook but the generator never sees it.|Inspect which passages were returned for the question first|2
Chunking;chunk size;chunks|divide documents into passages suited to indexing|Returned passages begin in the middle of a sentence and lack context.|Split on natural sections with a modest overlap|
Hybrid search and reranking;hybrid search;reranking;deduplication|combine keyword and semantic result lists and order them|Exact product codes are missed by the embedding index.|Merge lexical and vector results, remove repeats and reorder|1
Grounded answers;citations;faithfulness|tie each generated claim to a source passage|A user asks something no document covers and still gets an answer.|Refuse or say it is unsupported when no passage backs the claim|1
# AI evaluation
Precision;precision and recall|measure the fraction of positive predictions that are correct|Reviewers waste hours because many flagged items are fine.|Count correct flags as a share of all flags|
Rubric scoring;rubric;human evaluation|judge outputs against explicit criteria|Two reviewers give the same answer very different marks.|Write level descriptions with examples and check agreement|
Evaluation datasets;test set;golden set;benchmark|compare versions on fixed representative examples|Each prompt change is judged on a few new hand-picked questions.|Freeze a representative collection and rerun it for each version|
Error analysis;failure analysis;regression|classify failures to decide what to fix|The average score dropped and nobody knows why.|Sample the failures, group them by cause and rank the groups|3
# ETL
Idempotent loads;upsert;idempotency;merge|insert new keys and update existing ones on replay|A job was run twice and every sale now appears twice.|Write by key so that repeating the batch changes nothing|
Incremental extraction;incremental load;watermark;CDC|process only records that changed since the last run|Copying the full history every hour no longer finishes in time.|Track a high-water mark and fetch only later changes|1
Data quality checks;validation;data validation|stop bad records before they reach consumers|A supplier file arrived with half the usual rows and was published.|Assert volumes, keys and ranges before publishing the batch|
Staging and transformation;staging;transform|separate raw arrival from cleaned output|A faulty rule corrupted the only copy of the received data.|Keep the untouched input in its own area and rebuild from it|
# Data modeling
Keys and references;foreign key;primary key;referential integrity|enforce references to an existing parent record|Orders point to customer numbers that do not exist.|Declare the reference so that orphan rows are rejected|
Normalization;normal forms;3NF|store each fact once to avoid update anomalies|Changing one customer's city requires editing hundreds of orders.|Move customer attributes to their own table and reference it|1
Relationship cardinality;one-to-many;many-to-many;junction table|state how many rows on each side can be linked|A student takes many courses and a course has many students.|Introduce a linking table holding one row per pair|1
Dimensional modeling;star schema;fact table;dimension|arrange measures and descriptive tables for analysis|Analysts join fourteen tables to chart monthly sales.|Build a central table of measures surrounded by descriptive tables|2
# Spark
Partitioning;repartition;coalesce;partitions|redistribute records across a new number of partitions|A job over a large file runs on a single core.|Spread the records over more units of parallel work|
Shuffle and skew;shuffle;data skew|understand data movement between executors and uneven keys|One task runs for an hour while the rest end in seconds.|Find the dominant key and split or salt it|1
Lazy evaluation;transformations and actions;lineage|build a plan that runs only when a result is requested|Adding a filter line returns instantly and seems to do nothing.|Trigger the plan with an operation that returns or writes data|
Caching;cache;persist|reuse an expensive intermediate result|The same costly intermediate table is recomputed by five reports.|Keep the intermediate result in memory after first use|3
# Airflow
Task dependencies;task dependency;DAG;dependencies|ensure an upstream task succeeds before its downstream task runs|A report is built before its load has finished.|Declare the load as upstream of the report|
Retries and alerting;retry;retries|recover from transient failures automatically|A task fails nightly on a brief network fault and passes by hand.|Allow a few delayed repeat attempts before notifying someone|1
Scheduling and catchup;schedule;backfill;catchup|control which time intervals are run and when|Deploying a workflow with an old start date launches hundreds of runs.|Disable automatic processing of past intervals and backfill on purpose|1
Idempotent tasks;idempotency|make reruns produce the same result|Clearing and rerunning one day doubles that day's rows.|Overwrite the output for the interval instead of appending|2
# Git
Branching and merging;branch;merge;merge base|combine independent lines of work|Two features started from the same commit and both are finished.|Integrate one line of work into the other with both histories kept|2
Commit history;commit;squash;log|record small explained snapshots of work|Twelve commits named 'fix' make a review impossible.|Combine related snapshots and describe the reason for the change|
Rebasing;rebase|replay a branch on top of a new base|A private branch is behind and a linear history is wanted.|Move your unpublished commits onto the tip of the main line|1
Conflict resolution;merge conflict;conflict|reconcile overlapping edits to the same lines|Two people changed the same line and Git stopped.|Understand both intentions, edit the marked region and test|1
# Java
Interfaces and polymorphism;interface;polymorphism;inheritance|define a contract for multiple implementing classes|Code branches on payment type in ten places.|Depend on a shared contract and let each type supply its behaviour|
Arrays and collections;array;ArrayList;HashMap;collections|store and traverse groups of elements|A fixed-size buffer overflows when more readings arrive.|Use a resizable structure or size the buffer from the data|
Exceptions;checked exception;try-with-resources;exception handling|signal and handle failures explicitly|File handles stay open whenever parsing fails.|Open the resource in a construct that closes it on every path|
Equality and hashing;equals;hashCode|define when two objects count as the same|A key object is stored in a map but cannot be found again.|Override both comparison and hash methods consistently|2
# C++
Smart pointers;unique_ptr;shared_ptr;ownership|express exclusive ownership with automatic cleanup|Memory grows because an early return skips the delete.|Give ownership to an object that releases it on scope exit|3
Vectors and iterators;vector;std::vector;iterator;arrays|store a resizable contiguous sequence|An element reference is invalid after appending more items.|Reserve capacity or re-obtain access after growth|
RAII and object lifetime;RAII;destructor;constructor|tie resource release to scope exit|A mutex stays locked after an exception.|Acquire it in a guard object whose destructor releases it|
References and const;const;reference;pass by reference|avoid copies while limiting modification|Passing a large object to a read-only function is slow.|Pass it without copying and forbid modification|
# Algorithms
Binary search|halve a sorted search interval at each step|Finding one value in a sorted million-row array scans every row.|Compare with the middle and discard half each time|3
Prefix sums and array traversal;Array processing;prefix sum;two pointers;sliding window|answer range or subarray questions in one pass|Summing thousands of subranges repeats the same additions.|Store cumulative totals and subtract the endpoints|3
Complexity analysis;Big O;time complexity|estimate how cost grows with input size|A solution works for 100 items but never finishes for 100000.|Count operations as a function of input length before optimizing|
Graph traversal;BFS;DFS;graph|visit connected nodes systematically|You need the fewest hops between two stations.|Explore level by level from the start and mark visited nodes|3
Dynamic programming;memoization;DP|reuse answers to overlapping subproblems|A recursive solution recomputes the same inputs exponentially often.|Store each subproblem's result and look it up|3
# Testing
Regression tests;regression test;regression|catch a previously fixed bug returning|A defect fixed last month has reappeared.|Add an automated check reproducing the original defect|2
Assertions and unit tests;unit test;assertion|verify one small behaviour against an expected result|A test calls a function but passes whatever it returns.|Compare the output with a known expected value|
Parameterized tests;test matrix;boundary value;parametrize|cover many input combinations systematically|The same check is copied for each browser and role.|Run one check over the product of listed inputs|2
Mocks and isolation;mock;stub;test double|replace external dependencies during a check|Tests fail whenever the payment sandbox is offline.|Substitute a controlled stand-in for the outside service|2
# REST API
Pagination;page size|bound the number of results returned per request|Listing all orders returns 40 MB and times out.|Return a limited slice with a way to request the next one|
HTTP methods and idempotency;HTTP methods;idempotency;PUT;POST|choose request semantics that are safe to repeat|A client retried after a timeout and created two payments.|Accept a unique request key and return the first outcome again|
Status codes and errors;status code;error handling|tell clients precisely what went wrong|Every failure returns 200 with an error string inside.|Return a code matching the failure class and a structured body|
Authentication and authorization;authentication;authorization;JWT|verify identity and check permission for each resource|Changing the ID in the URL reveals another user's invoice.|Check that the caller owns the requested record|
# FastAPI
Request validation;Pydantic model;Pydantic;validation|validate a structured request body|Negative quantities reach the database.|Declare constraints on the input schema so bad bodies are rejected|
Dependency injection;Depends;dependencies|share setup such as sessions or current user between routes|Each route repeats the same code to open and close a session.|Declare a reusable provider that yields and cleans up|
Async endpoints;async;await;concurrency|serve other requests while waiting for I/O|One slow blocking call in a coroutine freezes all requests.|Use a non-blocking client or move the blocking call to a thread|
Response models;response_model;serialization|control exactly which fields leave the service|The user endpoint returns the password hash.|Declare an output schema that omits private fields|1
# PostgreSQL
Execution plans;EXPLAIN;EXPLAIN ANALYZE;query plan|inspect the planned database operations|A query became slow and the reason is unknown.|Read the operations and compare estimated with actual rows|
Indexing;index;B-tree;indexes|locate rows without scanning the whole table|Looking up one email reads all ten million rows.|Create an ordered access structure on the searched column|1
Transactions and isolation;transaction;ACID;isolation level;MVCC|make several changes succeed or fail together|A crash between debit and credit leaves balances wrong.|Wrap both changes so they commit or roll back as one unit|
Constraints;unique constraint;check constraint|reject data that breaks a rule at the database|Two simultaneous sign-ups created the same username.|Enforce uniqueness in the schema instead of checking first|
# System design
Replication;replica;high availability|keep redundant copies of a dataset on separate nodes|One disk failure makes the service unavailable.|Maintain synchronized copies and fail over between them|
Caching;cache;CDN|serve repeated reads from a faster store|The same product page query runs thousands of times a minute.|Hold the result close to readers with an expiry policy|4
Partitioning and sharding;sharding;shard key|split data so that writes scale across nodes|A single primary can no longer absorb the write volume.|Divide records by a well-distributed key across machines|1
Capacity estimation;back-of-the-envelope;capacity planning|size storage and traffic before choosing components|A design adds queues and clusters for ten requests a minute.|Calculate expected load and storage first|
# HTML
Form labels;label;accessibility|associate descriptive text with a form control|A screen reader announces a field only as 'edit text'.|Bind visible text to the control through its identifier|2
Form controls;input;form;name attribute|collect and submit named user values|A field is filled in but missing from the submitted data.|Give the control a unique name inside the submitted form|
Semantic structure;semantic HTML;landmark;heading|convey the meaning of page regions|Assistive users cannot jump to the main content.|Use elements that express headings, navigation and main regions|
Images and alternative text;alt text;alt|provide a text equivalent for visual content|A chart image is meaningless when it fails to load.|Describe the information it conveys in its text attribute|
# CSS
Responsive design;media query;breakpoint|apply a style only at specified viewport widths|Three columns are unreadable on a phone.|Switch to one column below a chosen width|3
Box model;padding;content-box;border-box|calculate the space an element occupies|A 100 percent wide panel with padding overflows its parent.|Include padding and border within the declared width|
Flexbox and grid;flexbox;grid;layout|distribute and align items in rows or columns|Cards of different heights will not line up evenly.|Lay the items out on tracks with shared alignment|2
Specificity and cascade;specificity;cascade|determine which competing rule wins|A new colour rule has no effect on one button.|Compare selector weights and order before adding overrides|
# JavaScript
Promises and async;Promise;async await;fetch|represent eventual completion of an asynchronous operation|A value is logged as pending instead of the server's data.|Wait for the operation to settle before using its result|3
Array methods;map;filter;reduce;arrays|transform collections without manual index loops|A loop with counters filters and totals a list incorrectly.|Chain a selection step and an accumulation step|
Closures and scope;closure;scope;let|retain access to variables from an enclosing function|Every delayed callback prints the final loop value.|Create a fresh binding for each iteration|
Equality and coercion;===;type coercion|compare values without surprising conversions|An empty string is treated as equal to zero.|Compare both type and value|
# TypeScript
Type narrowing;type guard;narrowing;typeof|narrow a union using a runtime check|Calling a string method on 'string or number' is rejected.|Test the runtime kind before using the specific method|2
Union and literal types;union type;literal type|limit a value to a fixed set of alternatives|A status field accepts the misspelling 'actve'.|List the allowed alternatives as the declared type|
Generics;generic;type parameter|preserve the relationship between input and output types|A helper returns 'any' and callers lose checking.|Parameterize the helper by the element type|2
Interfaces and object types;interface;object type;optional property|describe the shape of structured data|A missing property from an API crashes at runtime.|Declare the shape and mark what may be absent|
# React
State with hooks;useState;state|retain a local value across renders and schedule updates|Three increments in one handler add only one.|Derive each update from the pending previous value|2
Props and composition;props;components|pass data from a parent into reusable pieces|The same card markup is copied across six pages.|Extract one piece and supply its content as inputs|
Effects and data fetching;useEffect;effect|synchronize a component with an outside system|A request fires again after every render.|List the values it depends on and clean up when they change|1
List rendering and keys;key;keys;lists|identify items stably when a collection changes|Typed text jumps to another row after deleting an item.|Use a stable identifier for each row instead of its position|2
# Node.js
Event loop;non-blocking I/O;callback|schedule callbacks without a dedicated thread per request|A heavy calculation in one request stalls all others.|Move CPU-bound work off the main thread|
Middleware;Express;middleware chain|run shared steps before a request handler|Every handler repeats the same token check.|Register one step that runs ahead of all protected routes|
Streams;stream;backpressure|process large data piece by piece|Serving a 2 GB file exhausts memory.|Pipe the data through in chunks at the consumer's pace|1
Process errors and shutdown;unhandled rejection;graceful shutdown|fail and stop predictably in production|Deployments cut off requests that are still in progress.|Stop accepting work, finish current requests and then exit|1
# Linux
File permissions;chmod;chown;permissions|change file permission bits|A deployment script exists but cannot be executed.|Grant the execute right to the intended owner only|
Text processing;wc;grep;pipe;awk;pipes|filter and count lines by combining small tools|You need the number of error lines in a huge log.|Pass matching lines from one tool into a counting tool|
Processes and signals;ps;kill;process|inspect and control running programs|A port is still in use after the service was stopped.|Find the program holding it and ask it to terminate|
Service logs and systemd;systemd;journalctl;systemctl|manage and diagnose background services|A daemon does not come back after reboot.|Enable its unit and read its recent journal|3
# Networking
Name resolution;DNS|resolve a host name to an IP address|A site works by address but not by its name.|Query the resolver for the record and check its answer|
Latency and round trips;latency;RTT;round trip|estimate delay from distance and exchanges|An API is slow only for users on another continent.|Count the exchanges and reduce or shorten them|
TCP and connections;TCP;handshake;port|deliver ordered bytes reliably between endpoints|A client reports 'connection refused'.|Check that a process listens on that address and number|
HTTP and TLS;HTTP;TLS;HTTPS;certificate|exchange web messages confidentially|Browsers warn that a site's identity cannot be verified.|Install a valid certificate for that host name|3
# Docker
Volumes;volume;bind mount;persistence|retain stored data beyond a container lifetime|Database rows vanish whenever the service is recreated.|Mount managed storage at the data directory|2
Container lifecycle;container;run;restart policy|start, stop and replace running instances of an image|A crashed service stays down until someone notices.|Set a policy that starts it again after failure|
Image layers and builds;Dockerfile;image;layer cache;multi-stage build|package an application reproducibly and compactly|Each code change reinstalls every dependency.|Copy and install dependencies before copying the source|
Resource limits;memory limit;cgroups;cpu limit|cap what one workload may consume|One leaking service takes down its neighbours.|Set a ceiling on memory and CPU for that service|2
# Kubernetes
Deployments and desired state;Deployment;ReplicaSet;replicas|manage replica counts and rolling pod updates|A pod was deleted by hand and capacity stayed low.|Declare a replica count for a controller to maintain|
Rolling updates;maxSurge;rollout;maxUnavailable|replace versions gradually without downtime|A release briefly removed every healthy instance.|Bound how many extra and missing instances are allowed|1
Services and networking;Service;Ingress;ClusterIP|give a stable address to changing instances|Clients break each time an instance gets a new IP.|Route through a stable virtual endpoint selected by labels|1
Probes and debugging;readiness probe;liveness probe;kubectl describe|detect unhealthy instances and find the reason|Traffic reaches instances that are still starting.|Report readiness only after initialization has completed|1
# CI/CD
Rollback and release;rollback;deployment strategy;canary|restore a previous release after a failed deployment|Error rates triple straight after a release.|Redeploy the last known good version, then investigate|2
Pipeline stages;pipeline;stages;jobs|order build, test and deploy steps|A broken build reached production because tests ran afterwards.|Make deployment wait for the verification step|
Secrets and environments;secrets;environment variables|keep credentials out of code and logs|A deploy token is visible in the repository.|Revoke it and inject a new one from protected storage|
Build artifacts and caching;artifact;build cache|reuse one verified output across environments|Staging and production are built separately and behave differently.|Build once and promote the identical package|2
# AWS
Identity and access;IAM policy;IAM;least privilege|limit an identity to explicitly authorized cloud actions|A reporting job holds full administrator rights.|Allow only the actions and resources the job uses|
Cost estimation;instance hours;pricing;cost|project spend from usage and rates|A test environment left on doubled the bill.|Multiply running hours by rate and switch off idle resources|
Compute and storage choice;EC2;S3;Lambda|match a workload to a managed service|A script that runs one minute a day has its own server.|Use on-demand execution billed per run|2
Network isolation;VPC;security group;subnet|restrict which traffic can reach resources|A database accepts connections from the whole internet.|Place it privately and admit only the application tier|1
# Terraform
Plan and apply;plan;apply;terraform plan|preview infrastructure changes without applying them|A small edit may destroy a database.|Review the proposed create, update and destroy actions first|
State management;state;remote state;state lock|track which real resources the configuration owns|Two engineers applied at once and resources diverged.|Store the record centrally with locking|1
Modules and variables;module;variable|reuse configuration with different inputs|Three environments are maintained as copied folders.|Extract a shared definition and pass per-environment inputs|
Drift and imports;drift;import|reconcile manual changes with configuration|Someone edited a firewall rule in the console.|Detect the difference and either adopt it in code or revert it|2
# Monitoring
Alert thresholds;alert threshold;threshold|trigger a notification when a metric crosses a limit|Users report an outage before the team knows.|Notify on a sustained breach of a user-facing limit|2
Service metrics;metrics;SLI;SLO;golden signals|quantify the health users experience|Dashboards show CPU but nobody can say if users are affected.|Track latency, errors and traffic at the service edge|
Alert noise;alert grouping;alert fatigue|reduce repeated or unactionable notifications|One incident sends two hundred messages.|Group related notifications and silence known maintenance|1
Logs and traces;logging;tracing;trace|follow a single request across components|A checkout is slow but every service looks normal alone.|Propagate one identifier and inspect the span timings|2
# Quantitative reasoning
Averages and weighted means;weighted mean;average;mean|combine group averages while accounting for group sizes|A small class and a large class averages are simply averaged.|Weight each average by its number of members|2
Ratios and proportions;ratio;proportion|divide quantities by relative shares|A budget is shared one to three between two teams.|Find the size of one part, then multiply by each share|
Percentages;percent;percentage change|express change relative to a base|A price rises ten percent, then falls ten percent.|Apply each change to the current base in turn|2
Rates and work;speed;work rate|combine speeds or work rates|Two pipes fill a tank in different times.|Add the fractions completed per hour, then invert|2
# Portfolio project
Reproducibility;reproducible|let someone else obtain the same result|A reviewer cannot repeat your published result.|Pin versions, fix seeds and provide one run command|2
Documentation;README|document how a reviewer can reproduce a project|A visitor cannot tell what the repository does.|Open with purpose, setup, usage and limitations|
Success metrics and scope;baseline;success metric;scope|define what a finished result must achieve|The work keeps growing without an end.|Fix one measurable goal and compare it with a simple baseline|
Demonstrating decisions;trade-offs;case study|show the reasoning behind technical choices|The code works but interviewers ask why it is built that way.|Record the alternatives considered and the reason for each choice|3
# Interview preparation
Structured stories;STAR;behavioral|structure a story around situation, task, action and result|An answer about teamwork wanders for five minutes.|Set the context briefly, then your action and its outcome|
Technical trade-offs;trade-off;technical follow-up|defend a decision by comparing alternatives|You are asked why you did not choose another database.|Name the alternative, its benefit and why it fitted less well|
Clarifying questions;clarification;problem solving|confirm constraints before starting to solve|A design prompt gives no scale or users.|Ask about limits and priorities before proposing anything|
Mock practice and reflection;mock interview;reflection|improve delivery through timed rehearsal and review|You know the material but freeze under time pressure.|Rehearse aloud against a clock and note one improvement|1
""".strip()

# Positions of the concept exercised by (output question, practical question,
# coding question) in the Phase 3 bank. 0 means that item is arithmetic around
# the topic rather than evidence of one of its concepts, so it is excluded.
FORMS = {
    "Excel":(2,2),"SQL":(5,3),"Joins":(3,3),"Subqueries":(2,1),"Window functions":(1,3),"Python":(1,0,3),
    "NumPy":(1,3),"Pandas":(1,2),"Statistics":(1,2),"Probability":(3,2),"Data cleaning":(1,2),
    "Data visualization":(2,3),"Power BI":(1,2),"Business understanding":(1,3),"Requirements gathering":(1,3),
    "Process mapping":(2,2),"Machine learning":(1,1),"Scikit-learn":(2,3),"Deep learning":(2,2),"NLP":(1,3),
    "LLMs":(2,2),"RAG":(1,3),"AI evaluation":(1,2),"ETL":(1,1),"Data modeling":(3,2),"Spark":(1,1),
    "Airflow":(2,1),"Git":(2,1),"Java":(2,0,2),"C++":(2,0,2),"Algorithms":(1,0,2),"Testing":(0,3),
    "REST API":(1,1),"FastAPI":(1,1),"PostgreSQL":(0,1),"System design":(1,4),"HTML":(0,2),"CSS":(2,2),
    "JavaScript":(2,2),"TypeScript":(0,1),"React":(4,1),"Node.js":(0,0),"Linux":(2,1),"Networking":(2,2),
    "Docker":(2,4),"Kubernetes":(1,2),"CI/CD":(2,2),"AWS":(2,2),"Terraform":(1,1),"Monitoring":(1,3),
    "Quantitative reasoning":(1,2),"Portfolio project":(1,1),"Interview preparation":(0,0)}


def slug(text):
    text = text.lower().replace("c++","cpp").replace("#","sharp").replace(".js","js")
    return re.sub(r"[^a-z0-9]+","-",text).strip("-")


def parse():
    skills, current = {}, None
    for line in CONCEPTS.splitlines():
        if line.startswith("# "):
            current = skills.setdefault(line[2:],[])
            skill = line[2:]
            continue
        names,purpose,situation,fix,requires = line.split("|")
        name,*aliases = names.split(";")
        current.append(dict(key=f"{slug(skill)}.{slug(name)}",skill=skill,name=name,aliases=aliases,
            position=len(current)+1,purpose=purpose,situation=situation,fix=fix,
            requires=[int(x) for x in requires.split(",") if x]))
    for rows in skills.values():
        for row in rows:
            row["requires"] = [rows[i-1]["key"] for i in row["requires"]]
    return skills


SKILLS = parse()
BY_KEY = {row["key"]:row for rows in SKILLS.values() for row in rows}


def normalize(label):
    return " ".join(str(label or "").casefold().split())


def resolve(skill, label):
    """Map a question's concept label to one catalogue key, or None if unsupported.

    Exact names and aliases win. Otherwise a label may contain exactly one
    concept of the same skill as a whole phrase. Ambiguous labels stay unmapped.
    """
    rows, text = SKILLS.get(skill,[]), normalize(label)
    if not rows or not text or text==normalize(skill) and not any(normalize(r["name"])==text for r in rows):
        return None
    forms = {normalize(f"{skill} calculations"):0, normalize(f"{skill} application"):1, "array processing":2}
    if text in forms:
        position = (*FORMS.get(skill,()),0,0,0)[forms[text]]
        return rows[position-1]["key"] if position else None
    terms = {normalize(t):r["key"] for r in reversed(rows) for t in (*r["aliases"],r["name"])}
    if text in terms:
        return terms[text]
    found = {}
    for term,key in terms.items():
        if len(term)>2 and re.search(r"(?<!\w)"+re.escape(term)+r"(?!\w)",text):
            found.setdefault(key,term)
    return next(iter(found)) if len(found)==1 else None


def seed(conn, concepts, edges):
    from sqlalchemy.dialects.postgresql import insert
    fields = ("key","skill","name","position","purpose")
    conn.execute(insert(concepts).values([{f:r[f] for f in fields} for r in BY_KEY.values()]).on_conflict_do_nothing())
    conn.execute(insert(edges).values([dict(concept=r["key"],requires=p) for r in BY_KEY.values()
                                       for p in r["requires"]]).on_conflict_do_nothing())
