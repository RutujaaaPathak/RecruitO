"""Development stages and rubrics per project family.

    name | share of the hours | earlier stages it depends on (1-based)
    - requirement | code capabilities that show it | groups of words a written account must cover

A requirement with capabilities is demonstrated by code. A requirement without them is
a written decision, so a specific explanation is the evidence. Groups are separated by
";" and any word of a group counts. Capability names come from app.services.code_analysis.
"""
from app.services.capabilities import CAPABILITIES

DOCS = "docs"
FAMILIES = """
# ml | Machine learning
Problem understanding | 5 |
- State the prediction target and who uses the prediction | | predict,target,outcome,forecast,classify;user,team,business,customer,operator,manager
- Choose a success metric and say why it fits the cost of errors | | metric,accuracy,precision,recall,f1,mae,rmse,auc;because,cost,since,matters,worse
Dataset selection | 5 | 1
- Name the data source, its licence or terms and its limits | | source,dataset,data;licence,license,terms,limit,bias,coverage,missing
- Load the raw data with code | data_loading | load,read;csv,parquet,file,api,table
Data preprocessing | 15 | 2
- Handle missing, duplicate or invalid records deliberately | data_cleaning | missing,duplicate,invalid,null,outlier;drop,impute,fill,remove,keep
- Keep a held-out set untouched by preprocessing choices | data_split | test,holdout,split,validation;leak,before,unseen,separate
Exploratory data analysis | 10 | 3
- Summarize distributions and relationships | data_analysis | distribution,correlation,average,group,trend;because,shows,suggests,found
- Plot a finding that changed a modelling decision | visualization | chart,plot,histogram,graph;decision,changed,therefore,so
Feature engineering | 15 | 4
- Encode, scale or derive features in reusable code | features | feature,encode,scale,derive,transform;pipeline,fit,training
Model selection | 10 | 5
- Compare a simple baseline with at least one other model | baseline | baseline,simple,dummy,linear;compare,versus,better,worse
Model training | 15 | 6
- Train the chosen model reproducibly | training | train,fit,seed,random,parameters;reproducible,seed,config,fixed
Model evaluation | 10 | 7
- Report metrics on held-out data | evaluation | test,holdout,unseen,validation;metric,score,error,precision,recall,mae
- Analyse where the model fails | | error,fail,wrong,misclassified,worst;group,segment,class,case,because
Deployment | 10 | 8
- Serve or batch the prediction behind a validated interface | api | endpoint,api,batch,service;input,validate,schema
Documentation | 5 | 8
- Explain setup, results and limitations in a README | docs | install,run,setup;limitation,limit,risk

# deep | Deep learning and NLP
Problem understanding | 5 |
- State the inputs, outputs and the cost of a wrong output | | input,image,text,document;output,label,class,score;cost,wrong,error,risk
Dataset selection | 5 | 1
- Describe the data, its classes and its limits | | dataset,data;class,label,balance,imbalance;limit,bias,small,noise
- Load the examples with code | data_loading | load,read,dataset;batch,file,csv
Preparation pipeline | 15 | 2
- Turn raw examples into model inputs in reusable code | text_processing,features,deep_learning | token,normalize,resize,vector,encode;function,pipeline,batch
- Separate training, validation and test examples | data_split | train;validation,test,holdout
Baseline | 15 | 3
- Build a simple baseline before a neural model | baseline,training | baseline,simple,linear,majority;compare,reference
Model training | 25 | 4
- Train a model with a visible training loop or fit call | deep_learning,training | epoch,loss,optimizer,train;learning,batch,rate
Model evaluation | 15 | 5
- Report per-class results on unseen data | evaluation | precision,recall,f1,accuracy,confusion;test,unseen,validation
- Diagnose errors and overfitting | | overfit,error,confused,wrong;because,curve,class,example
Serving | 15 | 6
- Expose the model through a validated interface | api | endpoint,api,request;validate,schema,size,limit
Documentation | 5 | 6
- Explain setup, results and limitations in a README | docs | install,run,setup;limitation,limit,risk

# rag | Generative AI and retrieval
Problem understanding | 5 |
- Define who asks, which questions are in scope and what must be refused | | user,support,student,employee;question,scope;refuse,unsupported,unknown,decline
Corpus preparation | 15 | 1
- Collect permitted documents and record their source | | document,corpus,source;licence,license,permission,public,terms
- Split documents into traceable chunks | chunking | chunk,split,section;source,overlap,metadata,size
Retrieval | 25 | 2
- Embed and search the corpus | embeddings,vector_db | embed,vector,semantic;search,similar,nearest,index
- Compare retrieval settings on labelled questions | retrieval_eval | recall,mrr,hit,rank;question,labelled,labeled,expected
Grounded generation | 20 | 3
- Generate answers from retrieved context | rag | context,retrieved,prompt;answer,generate
- Cite sources and handle unsupported questions | | cite,citation,source;unsupported,refuse,unknown,missing
Evaluation | 15 | 4
- Measure answer quality on a fixed question set | retrieval_eval,testing | faithful,correct,relevant,score;fixed,set,question
- Try prompt injection and record what happened | | injection,ignore,malicious,instruction;blocked,result,failed,passed
Service | 15 | 4
- Provide a validated endpoint with timeouts and error handling | api | endpoint,api;timeout,error,retry,validate
Documentation | 5 | 5
- Explain setup, costs, privacy and limitations in a README | docs | install,run,setup;cost,privacy,limitation

# analytics | Data analytics
Business question | 10 |
- Turn a stakeholder question into measurable KPIs | | question,stakeholder,manager,decision;kpi,metric,measure,rate
Data collection | 10 | 1
- Record the source, period and known gaps of the data | | source,dataset;period,year,date,month;gap,missing,limit
- Load the data with SQL or code | data_loading,sql_query | load,import,read,query;table,csv,database
Data cleaning | 20 | 2
- Resolve missing, duplicate and inconsistent records with documented rules | data_cleaning | missing,duplicate,inconsistent,cancel;rule,removed,kept,replaced
Analysis | 25 | 3
- Answer the question with grouped or joined calculations | data_analysis,sql_query | group,join,average,total,cohort,rank;result,shows,found
- Check a result another way | testing | check,verify,reconcile,compare;total,sample,source,match
Dashboard | 20 | 4
- Present the KPIs in a readable, filterable form | visualization | chart,dashboard,filter,axis;reader,manager,user,compare
Recommendations | 10 | 5
- Recommend actions and state the uncertainty | | recommend,should,action;uncertain,assume,limit,cannot,confidence
Documentation | 5 | 5
- Explain how to reproduce the analysis | docs | reproduce,run,refresh,setup;source,limitation,assumption

# data | Data engineering
Source and contract | 10 |
- Describe the source, volume, refresh schedule and schema | | source,file,api;daily,hourly,schedule,volume,rows;schema,column,type
Data model | 15 | 1
- Create tables with keys and constraints | schema | table,fact,dimension;key,constraint,grain
Extraction | 15 | 1
- Extract in bounded, resumable steps | etl,data_loading | extract,download,fetch;resume,batch,page,checkpoint,bounded
Transformation | 20 | 2,3
- Clean and conform records in reusable code | data_cleaning,etl,spark | clean,transform,conform,cast;function,rule,step
Loading | 15 | 4
- Make reruns safe with idempotent writes | idempotent_load | idempotent,upsert,merge,rerun;duplicate,key,conflict
Data quality | 10 | 5
- Test row counts, keys and value ranges | testing | check,test,expect;null,unique,count,range
Orchestration | 10 | 5
- Schedule dependent steps with retries | orchestration | schedule,dag,cron;retry,dependency,fail
Documentation | 5 | 6
- Explain setup, lineage and recovery | docs | run,setup;lineage,recover,limitation

# backend | Backend development
Requirements | 5 |
- Define resources, actors and rules that must never be broken | | resource,entity,order,booking,account;user,admin,role;must,never,rule,invariant
API design | 10 | 1
- Specify endpoints, status codes and error shapes | | endpoint,route,resource;status,404,409,422,error
Data model | 15 | 2
- Create a schema with keys and constraints | schema | table,relation;key,constraint,unique,index
Core endpoints | 25 | 3
- Implement validated endpoints | api | endpoint,request;validate,schema,response
- Persist data through the database layer | database | transaction,session,query;commit,save,insert
Authentication and authorization | 15 | 4
- Authenticate users and check ownership | auth | token,password,hash,session;owner,role,permission
Testing | 15 | 5
- Test success, failure and boundary cases | testing | test,assert;invalid,failure,boundary,edge
Packaging | 10 | 6
- Build a container image for the service | docker | image,container,docker;port,command,layer
Documentation | 5 | 6
- Explain setup, decisions and limitations | docs | run,setup,install;limitation,decision,trade

# frontend | Frontend development
Requirements | 10 |
- Describe users, main tasks and accessibility needs | | user,visitor,commuter,team;task,goal,find;keyboard,contrast,screen,accessible
Interface design | 10 | 1
- Sketch the screens and list loading, empty and error states | | screen,layout,page;loading,empty,error
Components | 25 | 2
- Build reusable components | frontend | component,props;reuse,shared,split
- Type the data the interface receives | typescript | type,interface;api,response,data
Data and state | 20 | 3
- Load remote data and manage state | client_data | fetch,request,state;loading,error,cache
Accessibility and responsiveness | 10 | 4
- Support keyboards and small screens | | keyboard,focus,label,aria;mobile,small,responsive,width
Testing | 15 | 4
- Test behaviour a user relies on | testing | test,assert,expect;click,type,render,user
Documentation | 10 | 6
- Explain setup, structure and limitations | docs | run,setup,install;limitation,structure

# fullstack | Full stack development
Requirements | 5 |
- Define roles, main journeys and rules that must hold | | user,role,admin,customer;journey,flow,task;must,rule,never
Data model | 10 | 1
- Create a schema with keys and constraints | schema | table,relation,collection;key,constraint,unique,index
API | 20 | 2
- Implement validated endpoints | api | endpoint,request;validate,schema,response
- Persist data through the database layer | database | transaction,query,save;commit,insert,update
Authentication and authorization | 10 | 3
- Authenticate users and check ownership | auth | token,password,hash,session;owner,role,permission
Interface | 25 | 3
- Build reusable components | frontend | component,props;reuse,shared,split
- Load data and handle loading and failure states | client_data | fetch,request,state;loading,error,retry
Testing | 15 | 4,5
- Test the API or interface automatically | testing | test,assert,expect;invalid,failure,click,edge
Packaging | 10 | 6
- Build and run the whole application in containers | docker | image,container,compose;port,service,volume
Documentation | 5 | 6
- Explain setup, decisions and limitations | docs | run,setup,install;limitation,decision,trade

# devops | DevOps
Service and goals | 10 |
- Describe the service, its failure modes and a delivery goal | | service,application;fail,outage,error,rollback;minutes,frequency,time,goal
Packaging | 20 | 1
- Build a small, reproducible image | docker | image,layer,stage;pinned,small,reproducible,cache
Automated checks | 20 | 2
- Run tests on every change | ci | pipeline,workflow,build;test,lint,check
Deployment | 20 | 3
- Describe the running service as configuration | kubernetes,iac,compose | deploy,manifest,service;replica,health,probe,environment
- Gate a rollout and rehearse a rollback | | rollback,previous,revert;health,check,gate,approval
Observability | 15 | 4
- Export metrics or logs with an actionable alert | monitoring | metric,log,alert;latency,error,threshold
Security | 10 | 3
- Keep secrets out of the repository and limit privileges | | secret,credential,token;least,privilege,scan,user
Documentation | 5 | 5
- Write a runbook | docs | run,restore,runbook;alert,failure,limitation

# cloud | Cloud engineering
Requirements | 10 |
- State users, data sensitivity, availability and budget | | user,traffic,request;sensitive,private,public;budget,cost,availability
Architecture | 15 | 1
- Justify the network and service boundaries | | network,subnet,region,service;because,trade,isolate,instead
Infrastructure as code | 30 | 2
- Define the resources in reviewable code | iac | terraform,template,module;variable,plan,state
- Apply least-privilege access | | role,policy,permission;least,only,deny,restrict
Application packaging | 15 | 3
- Package the workload | docker,api | image,container,function;port,runtime,environment
Monitoring and cost | 15 | 3
- Define alerts and a cost estimate | monitoring | alert,metric,dashboard;cost,budget,estimate
Recovery | 10 | 4
- Rehearse a restore or failover on paper or in a sandbox | | restore,backup,failover;minutes,recovery,step,lost
Documentation | 5 | 4
- Explain how to review, apply and destroy the stack | docs | plan,apply,destroy;cost,limitation

# software | Software engineering
Problem definition | 10 |
- Define inputs, outputs, limits and edge cases | | input,output;limit,size,edge,empty,invalid
Algorithm design | 20 | 1
- Choose data structures and state their complexity | | heap,graph,queue,map,tree,array,index;complexity,log,linear,time,memory
Core implementation | 30 | 2
- Model the domain with cohesive classes or modules | oop,modularity | class,module,interface;responsibility,separate,single
Error handling | 10 | 3
- Reject invalid input with specific errors | error_handling | error,exception,invalid;raise,throw,message,reject
Testing | 20 | 3
- Test normal, boundary and failure cases | testing | test,assert;boundary,empty,failure,edge
Documentation | 10 | 5
- Explain usage, complexity and limitations | docs | usage,example,run;complexity,limitation

# business | Business analysis
Stakeholders and question | 15 |
- Identify stakeholders and the decision they face | | stakeholder,manager,customer,team;decision,choose,problem
Requirements | 20 | 1
- Write testable acceptance criteria | | acceptance,criteria,given,when,must;measure,test,verify,threshold
Current process | 15 | 1
- Map the current process and its bottleneck | | process,step,handoff,queue;bottleneck,delay,wait,rework
Data analysis | 25 | 2,3
- Calculate the KPIs from data | data_analysis,sql_query | kpi,rate,average,total;calculated,formula,query,pivot
- Reconcile the figures with the source | | reconcile,check,match,compare;source,total,row
Proposal | 15 | 4
- Compare options with costs, risks and assumptions | | option,alternative,instead;cost,risk,assume,benefit
Documentation | 10 | 5
- Produce a report a manager can act on | docs | summary,report,recommend;limitation,next,owner
"""


def parse():
    families = {}
    for line in FAMILIES.strip().splitlines():
        if line.startswith("# "):
            key, label = (v.strip() for v in line[2:].split("|"))
            stages = families.setdefault(key,dict(label=label,stages=[]))["stages"]
        elif line.startswith("- "):
            text, caps, groups = (v.strip() for v in line[2:].split("|"))
            caps = [c.strip() for c in caps.split(",") if c.strip()]
            assert all(c in CAPABILITIES for c in caps),line
            row = stages[-1]
            row["requirements"].append(dict(id=f"{len(stages)}.{len(row['requirements'])+1}",text=text,code=caps,
                terms=[[w.strip() for w in g.split(",")] for g in groups.split(";")]))
        elif line.strip():
            name, share, needs = (v.strip() for v in line.split("|"))
            stages.append(dict(key=name.lower().replace(" ","-"),title=name,share=int(share),requirements=[],
                               needs=[int(n) for n in needs.split(",") if n]))
    return families


STAGES = parse()
