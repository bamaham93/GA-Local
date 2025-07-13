from django.forms import ModelForm
from .models import Shed


class ShedForm(ModelForm):
    class Meta:
        model = Shed
        fields = "__all__"
        exclude = ['reviewed_by_1', 'reviewed_by_2', 'reviewed_at_1', 'reviewed_at_2']
