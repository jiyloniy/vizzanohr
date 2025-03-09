from django.db import models

from employer.models.models import Branch


class Calendar(models.Model):

    branch = models.ForeignKey(Branch, on_delete=models.CASCADE)
    date = models.DateField()
    name = models.CharField(max_length=300,null=True,blank=True)
    is_notworkday = models.BooleanField(default=False)
    is_holiday = models.BooleanField(default=False)
    def __str__(self):
        return self.name

    class Meta:
        unique_together = ('branch', 'date')
        ordering = ['date']
        verbose_name_plural = 'calendars'
        db_table = 'calendars'

