"""Skill names, their spellings and what each one implies.

    canonical | label | other spellings | what using it also shows

"Also shows" is one-directional: FastAPI work shows Python and API development, but knowing
Python does not show FastAPI. An implied skill is reported as related, never as demonstrated.
"""
import re
from functools import lru_cache

DATA = """
python|Python|python3,python 3|
java|Java|core java,java 8,java 11,java 17|
javascript|JavaScript|js,es6,ecmascript|
typescript|TypeScript|ts|javascript
c++|C++|cpp|
c#|C#|c sharp|
go|Go|golang|
rust|Rust||
ruby|Ruby||
php|PHP||
swift|Swift||ios
kotlin|Kotlin||
scala|Scala||
r|R|r programming|statistics
sql|SQL|structured query language|
bash|Bash|shell scripting,shell script,shell|linux
powershell|PowerShell||
html|HTML|html5|
css|CSS|css3|
react|React|reactjs,react.js,react js|javascript,frontend development
redux|Redux||react
vue|Vue|vue.js,vuejs,vue js|javascript,frontend development
angular|Angular|angularjs|typescript,frontend development
next.js|Next.js|nextjs,next js|react,javascript
svelte|Svelte||javascript,frontend development
tailwind|Tailwind CSS|tailwind css,tailwindcss|css
sass|Sass|scss|css
webpack|Webpack||
vite|Vite||
jquery|jQuery||javascript
node.js|Node.js|nodejs,node js,node|javascript,backend development
express|Express|express.js,expressjs,express js|node.js,rest api
nestjs|NestJS|nest.js|node.js,typescript,rest api
django|Django|django rest framework,drf|python,backend development
flask|Flask||python,backend development
fastapi|FastAPI|fast api|python,rest api,backend development
spring boot|Spring Boot|springboot,spring|java,backend development
rails|Ruby on Rails|ruby on rails|ruby,backend development
laravel|Laravel||php,backend development
.net|.NET|dotnet,asp.net,.net core|c#
rest api|REST APIs|rest apis,restful,restful api,restful apis,restful services,rest endpoints,rest endpoint,rest services,rest interface,api development,api endpoints,web services,web apis,backend apis|backend development
graphql|GraphQL||
grpc|gRPC||
microservices|Microservices|micro services,microservice|backend development
backend development|Backend development|back-end development,backend services,server-side development,backend engineering|
frontend development|Frontend development|front-end development,user interfaces,web interfaces,ui development,front end development|
postgresql|PostgreSQL|postgres,psql|sql,relational databases
mysql|MySQL||sql,relational databases
sql server|SQL Server|mssql,t-sql|sql,relational databases
sqlite|SQLite||sql,relational databases
oracle|Oracle Database|oracle db,pl/sql|sql,relational databases
mongodb|MongoDB|mongo|nosql
redis|Redis||nosql
cassandra|Cassandra||nosql
dynamodb|DynamoDB||nosql,aws
elasticsearch|Elasticsearch|elastic search|
nosql|NoSQL|no-sql|
relational databases|Relational databases|rdbms,relational database|sql
window functions|SQL window functions|sql window functions,window function,row_number,running totals|sql
joins|SQL joins|sql joins|sql
data modeling|Data modeling|data modelling,schema design,database design,database schema|
hadoop|Hadoop|hdfs|
spark|Apache Spark|apache spark,pyspark|data engineering
kafka|Apache Kafka|apache kafka|
airflow|Apache Airflow|apache airflow|data engineering
etl|ETL|elt,data pipeline,data pipelines|data engineering
data engineering|Data engineering||
snowflake|Snowflake||sql
databricks|Databricks||spark
bigquery|BigQuery|big query|sql,gcp
pandas|Pandas||python,data analysis
numpy|NumPy||python
polars|Polars||python
excel|Excel|ms excel,microsoft excel,advanced excel,spreadsheets|
power bi|Power BI|powerbi|data visualization
tableau|Tableau||data visualization
data visualization|Data visualization|data visualisation,dashboards,dashboard,matplotlib,seaborn,plotly|
data analysis|Data analysis|data analytics,exploratory data analysis,eda,analyzing data,analysing data|
data cleaning|Data cleaning|data wrangling,data preprocessing,cleaned data|
statistics|Statistics|statistical analysis,hypothesis testing,a/b testing,statistical modelling|
machine learning|Machine learning|ml,ml models,predictive models,predictive modelling,predictive modeling|
deep learning|Deep learning|neural networks,neural network,cnn,rnn,lstm|machine learning
scikit-learn|Scikit-learn|sklearn,scikit learn|machine learning,python
xgboost|XGBoost|lightgbm,gradient boosting|machine learning
tensorflow|TensorFlow|tensor flow|deep learning,python
pytorch|PyTorch|torch|deep learning,python
keras|Keras||deep learning,python
nlp|NLP|natural language processing,text classification,sentiment analysis|machine learning
computer vision|Computer vision|opencv,image classification,object detection|machine learning
llm|LLMs|llms,large language models,large language model,gpt,generative ai,genai,gen ai,prompt engineering|
rag|RAG|retrieval augmented generation,retrieval-augmented generation|llm
langchain|LangChain||llm
hugging face|Hugging Face|huggingface,transformers|nlp
mlops|MLOps|ml ops,model deployment,mlflow|
regression|Regression|linear regression,logistic regression|machine learning
classification|Classification|classifier|machine learning
aws|AWS|amazon web services,ec2,s3,aws lambda|cloud platforms
azure|Azure|microsoft azure|cloud platforms
gcp|Google Cloud|google cloud,google cloud platform|cloud platforms
cloud platforms|Cloud platforms|cloud,cloud computing,cloud services|
docker|Docker|containerization,containerisation,containers,dockerized,docker compose|
kubernetes|Kubernetes|k8s,helm,eks,gke|docker
terraform|Terraform|infrastructure as code|
ansible|Ansible||
jenkins|Jenkins||ci/cd
github actions|GitHub Actions|gitlab ci|ci/cd
ci/cd|CI/CD|ci cd,cicd,continuous integration,continuous delivery,continuous deployment|
linux|Linux|unix,ubuntu|
nginx|Nginx||
git|Git|version control,github,gitlab|
prometheus|Prometheus||monitoring
grafana|Grafana||monitoring
monitoring|Monitoring|observability,logging and monitoring|
serverless|Serverless||cloud platforms
testing|Software testing|automated tests,automated testing,test automation,unit tests,unit testing,integration tests,integration testing,tdd,test cases|
pytest|pytest||testing,python
jest|Jest||testing,javascript
junit|JUnit||testing,java
selenium|Selenium|cypress,playwright|testing
flutter|Flutter|dart|
react native|React Native||react
android|Android|android development|
ios|iOS|ios development|
system design|System design|software architecture,distributed systems|
oop|Object-oriented programming|object oriented programming,object-oriented programming,object oriented design|
algorithms|Algorithms|data structures,data structures and algorithms,dsa|
networking|Networking|tcp/ip,computer networks|
cybersecurity|Cybersecurity|information security,application security,penetration testing|
authentication|Authentication|oauth,jwt,oauth2,single sign-on|
figma|Figma||
jira|Jira||
salesforce|Salesforce||
sap|SAP|sap hana,abap|
requirements gathering|Requirements gathering|requirement gathering,requirements analysis,gathered requirements|
agile|Agile|scrum,kanban,agile methodologies|
project management|Project management|project planning|
communication|Communication|communication skills,written communication,verbal communication,presentation skills|
leadership|Leadership|team leadership,people management|
teamwork|Teamwork|team player,collaboration,collaborate,collaborative|
problem solving|Problem solving|problem-solving,analytical thinking,analytical skills|
stakeholder management|Stakeholder management|stakeholder communication|
"""
SOFT = {"communication","leadership","teamwork","problem solving","stakeholder management","project management","agile"}
# How soft skills show up in described work.
SHOWN = dict(communication=r"\b(?:present(?:ed|ing) (?:to|findings|results)|explained|documented|wrote (?:the )?(?:documentation|guides?|reports?))\b",
    leadership=r"\b(?:led|mentor(?:ed|ing)|managed a team|coordinated a team|captain|headed)\b",
    teamwork=r"\b(?:team of|with (?:a|the) team|collaborated|paired with|cross-functional|worked with)\b",
    stakeholder_management=r"\b(?:stakeholders?|clients?|business users)\b",
    problem_solving=r"\b(?:debugged|diagnosed|root cause|resolved|solved|troubleshot)\b",
    project_management=r"\b(?:planned|scheduled|coordinated|prioriti[sz]ed|roadmap)\b",
    agile=r"\b(?:sprints?|stand-?ups?|backlog|retrospectives?)\b")

LABEL, ALIAS, IMPLIES = {}, {}, {}
for row in DATA.strip().splitlines():
    name, label, other, also = row.split("|")
    LABEL[name] = label
    IMPLIES[name] = tuple(a for a in also.split(",") if a)
    for spelling in [name,label.lower()]+[o for o in other.split(",") if o]:
        ALIAS[spelling] = name
assert all(i in LABEL for v in IMPLIES.values() for i in v)
CASED = {"go":r"(?:Go|GO)(?!\s+(?:to|through|for|above|beyond|the|live|over)\b)","r":r"R","ts":r"TS","ml":r"ML","rag":r"RAG","node":r"Node|NODE|node","express":r"Express","spring":r"Spring",
         "swift":r"Swift","rust":r"Rust","cloud":r"[Cc]loud","containers":r"[Cc]ontainers","sap":r"SAP","dsa":r"DSA","shell":r"[Ss]hell","rails":r"Rails"}


def bounded(pattern):
    return r"(?<![\w+#.@/-])(?:"+pattern+r")(?![\w+#]|-\w|\.\w)"


def spelled(name):
    return CASED.get(name) or "(?i:"+re.escape(name).replace(r"\ ",r"[\s-]+").replace(r"\-",r"[\s-]?")+")"


def _table(spellings):
    return re.compile("|".join(f"(?P<t{n}>{bounded(spelled(a))})" for n,a in spellings))


# One pattern per first letter. A single pattern of every spelling, tried at every character, took most of the time of a candidate search.
_spellings = list(enumerate(sorted(ALIAS,key=len,reverse=True)))
_names = [ALIAS[a] for _,a in _spellings]
_all = _table(_spellings)
_first = {c:_table([(n,a) for n,a in _spellings if a[0]==c]) for c in {a[0] for a in ALIAS}}
_start = re.compile(r"(?<![\w+#.@/-])\S")


def find(text):
    """(canonical, start, end) for every known skill, longest spelling first."""
    out, at = [], 0
    while (s := _start.search(text,at)):
        at = s.start()
        # A letter outside ASCII can equal an ASCII one without case, so the full pattern decides there.
        table = _first.get(text[at].lower()) if text[at].isascii() else _all
        m = table.match(text,at) if table else None
        if m:
            out.append((_names[int(m.lastgroup[1:])],m.start(),m.end()))
        at = m.end() if m else at+1
    # Slash lists such as "Django/Flask" hide the second name from the boundary rule.
    for m in re.finditer(r"/([A-Za-z][\w.+#]*)",text):
        name = ALIAS.get(m[1].lower())
        if name and not any(a<=m.start(1)<b for _,a,b in out):
            out.append((name,m.start(1),m.end(1)))
    for m in re.finditer(r"([A-Za-z][\w.+#]*)/(?=[A-Za-z])",text):
        name = ALIAS.get(m[1].lower())
        if name and not any(a<=m.start(1)<b for _,a,b in out):
            out.append((name,m.start(1),m.end(1)))
    return sorted(out,key=lambda x:x[1])


@lru_cache(4096)
def names(text):
    return frozenset(n for n,_,_ in find(text))


def squash(name):
    return re.sub(r"[\s._-]","",name.lower())


# "Power-BI" and "Type Script" are the names they look like.
SQUASHED = {squash(a):n for a,n in ALIAS.items() if len(squash(a))>3}


def canonical(name):
    """Known skills share one spelling. Anything else is matched literally."""
    name = " ".join(str(name).split()).strip(" .,;")
    return ALIAS.get(name.lower()) or SQUASHED.get(squash(name)) or name.lower()


def label(name):
    return LABEL.get(name) or name


@lru_cache(2048)
def literal(name):
    return re.compile(bounded(spelled(name)))


def mentions(name, text):
    """True when the text names the skill in any known spelling."""
    return name in names(text) if name in LABEL else bool(literal(name).search(text))


def implied(name):
    """Every skill that using `name` also shows."""
    out, todo = set(), [name]
    while todo:
        for n in IMPLIES.get(todo.pop(),()):
            if n not in out:
                out.add(n)
                todo.append(n)
    return out


SHOWS = {n:implied(n) for n in LABEL}


def shown_by(name):
    """Skills whose use also shows `name`."""
    return {n for n,v in SHOWS.items() if name in v}
