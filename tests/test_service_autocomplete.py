from apps.services.forms import ServiceCreateForm, ServiceForm, ServiceCategoryForm

def test_service_name_disables_browser_history():
    for form_class in (ServiceCreateForm, ServiceForm, ServiceCategoryForm):
        assert form_class().fields["name"].widget.attrs["autocomplete"] == "off"
