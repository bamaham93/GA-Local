from django import forms

class FormatterForms(forms.Form):
    """
    """
    serial = forms.CharField(max_length=50)
    initials = forms.CharField(max_length=5)
