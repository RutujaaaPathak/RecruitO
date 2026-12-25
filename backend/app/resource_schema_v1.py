"""Frozen schema for revision 0035. It only adds tables beside the learning library."""
import sqlalchemy as sa


def define(metadata):
    def table(name, *args):
        return sa.Table("learning_"+name, metadata, *args)

    def ref(name, target, **kw):
        return sa.Column(name, sa.ForeignKey(target), nullable=kw.pop("nullable",False), **kw)

    # Facts about a resource. A missing value means the source does not publish it.
    details = table("resource_details", ref("resource","learning_resources.key",primary_key=True),
        sa.Column("provider",sa.Text), sa.Column("part",sa.Text), sa.Column("seconds",sa.Integer),
        sa.Column("checked",sa.Date), sa.CheckConstraint("seconds > 0"))
    tags = table("resource_concepts", ref("resource","learning_resources.key",primary_key=True),
        ref("concept","skill_concepts.key",primary_key=True,index=True))
    # Why a recommendation was made, using the candidate's records at that moment.
    context = table("recommendation_details",
        ref("recommendation","learning_recommendations.id",primary_key=True),
        ref("concept","skill_concepts.key",nullable=True), sa.Column("facts",sa.JSON,nullable=False),
        sa.Column("tip",sa.Text))
    return dict(details=details,tags=tags,context=context)
