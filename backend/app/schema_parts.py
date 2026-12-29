"""Column helpers shared by the frozen schemas from revision 0040 on."""
import sqlalchemy as sa

from app.resume_schema_v1 import one_of  # noqa: F401


def col(name, typ=sa.Text, **kw):
    return sa.Column(name, typ, nullable=False, **kw)


def maybe(name, typ=sa.Text, **kw):
    return sa.Column(name, typ, nullable=True, **kw)


def ref(name, target, delete="CASCADE", nullable=False, **kw):
    return sa.Column(name, sa.ForeignKey(target,ondelete=delete), nullable=nullable, **kw)


def person(name, nullable=False, **kw):
    """People are never removed by a cascade. Closing an account purges or anonymises instead."""
    return ref(name,"users.id",None,nullable,**kw)


def pk():
    return col("id",sa.Integer,primary_key=True)


def when(name):
    return sa.Column(name, sa.DateTime(timezone=True))


def stamp(name="created"):
    return col(name,sa.DateTime(timezone=True),server_default=sa.func.now())


def flag(name, default="false"):
    return col(name,sa.Boolean,server_default=default)


def number(name, default="1"):
    return col(name,sa.Integer,server_default=default)
