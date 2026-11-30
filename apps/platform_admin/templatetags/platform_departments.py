from django import template
from apps.platform_admin.department_catalog import DEPARTMENTS
register = template.Library()

@register.simple_tag
def department_navigation():
    return [(slug,title,icon) for slug,title,icon,_ in DEPARTMENTS]
