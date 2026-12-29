"""The vocabulary shared by code analysis, rubrics, viva questions and skill evidence.

    key: (label, catalogue skills it can support)

A capability supports a skill as practical evidence. It never sets a knowledge estimate.
"""
CAPABILITIES = {
    "python": ("Python programming",("Python",)),
    "javascript": ("JavaScript programming",("JavaScript",)),
    "typescript": ("TypeScript types",("TypeScript",)),
    "java": ("Java programming",("Java",)),
    "sql_query": ("SQL querying",("SQL",)),
    "sql_joins": ("SQL joins",("Joins",)),
    "sql_subqueries": ("SQL subqueries and CTEs",("Subqueries",)),
    "sql_windows": ("SQL window functions",("Window functions",)),
    "schema": ("Database schema design",("Data modeling",)),
    "oop": ("Object-oriented programming",()),
    "modularity": ("Functions and modularity",()),
    "error_handling": ("Specific error handling",()),
    "api": ("Backend API development",("REST API",)),
    "fastapi": ("FastAPI endpoints",("FastAPI",)),
    "node": ("Node.js services",("Node.js",)),
    "frontend": ("Frontend components",("React",)),
    "client_data": ("Client data and state",("React",)),
    "database": ("Database interaction",()),
    "postgres": ("PostgreSQL use",("PostgreSQL",)),
    "auth": ("Authentication",()),
    "data_loading": ("Data loading",()),
    "data_cleaning": ("Data cleaning",("Data cleaning",)),
    "data_analysis": ("Data aggregation and joining",("Pandas",)),
    "arrays": ("Array computation",("NumPy",)),
    "visualization": ("Data visualization",("Data visualization",)),
    "features": ("Feature engineering",("Scikit-learn",)),
    "data_split": ("Held-out data split",("Machine learning",)),
    "baseline": ("Baseline comparison",("Machine learning",)),
    "training": ("Model training",("Machine learning","Scikit-learn")),
    "evaluation": ("Model evaluation",("Machine learning",)),
    "deep_learning": ("Deep learning",("Deep learning",)),
    "text_processing": ("Natural language processing",("NLP",)),
    "llm": ("Language model calls",("LLMs",)),
    "embeddings": ("Text embeddings",("NLP",)),
    "vector_db": ("Vector search",("RAG",)),
    "chunking": ("Document chunking",("RAG",)),
    "rag": ("Retrieval-augmented generation",("RAG",)),
    "retrieval_eval": ("Retrieval evaluation",("AI evaluation",)),
    "etl": ("Extract and load steps",("ETL",)),
    "idempotent_load": ("Rerun-safe loading",("ETL",)),
    "spark": ("Spark processing",("Spark",)),
    "orchestration": ("Workflow orchestration",("Airflow",)),
    "testing": ("Automated tests",("Testing",)),
    "docker": ("Container configuration",("Docker",)),
    "compose": ("Multi-container configuration",("Docker",)),
    "ci": ("CI/CD configuration",("CI/CD",)),
    "kubernetes": ("Kubernetes configuration",("Kubernetes",)),
    "iac": ("Infrastructure as code",("Terraform",)),
    "monitoring": ("Metrics and logging",("Monitoring",)),
    "docs": ("Documentation",()),
}
LEVELS = {1:"Mentioned in documentation",2:"Declared as a dependency",3:"Imported only",4:"Used in code",
          5:"Implemented",6:"Implemented with tests"}


def label(key):
    return CAPABILITIES[key][0]


def phrase(text):
    """A label inside a sentence: "backend API development", with names such as Python kept."""
    first = text.split()[0]
    return text if first in ("Python","Java","Kubernetes","Spark") or not first[1:].islower() and "-" not in first else text[0].lower()+text[1:]


def lines(start, end):
    return f"line {start}" if end in (None,start) else f"lines {start} to {end}"
