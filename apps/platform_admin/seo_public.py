from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from apps.website.seo import meta
from apps.platform_admin.models import ContentLanding


def landing(request, slug):
    page=get_object_or_404(ContentLanding,is_published=True,slug=slug)
    return render(request,"website/content_landing.html",{"page":page,**meta(request,page.title+" | BeautyOS",page.description,
        canonical=reverse("website:content_landing",kwargs={"slug":slug}))})
