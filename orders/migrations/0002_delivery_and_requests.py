import django.db.models.deletion
import django.utils.timezone
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('orders', '0001_initial'),
    ]

    operations = [
        migrations.AddField(
            model_name='order',
            name='delivered_at',
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.CreateModel(
            name='OrderRequest',
            fields=[
                ('id', models.BigAutoField(db_column='request_id', primary_key=True, serialize=False)),
                ('type', models.CharField(choices=[('Cancel', 'Cancellation'), ('Return', 'Return')], max_length=6)),
                ('reason', models.TextField()),
                ('status', models.CharField(choices=[('Pending', 'Pending'), ('Approved', 'Approved'), ('Rejected', 'Rejected')], default='Pending', max_length=8)),
                ('created_at', models.DateTimeField(default=django.utils.timezone.now, editable=False)),
                ('order', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='requests', to='orders.order')),
            ],
            options={
                'db_table': 'Order_Requests',
                'constraints': [models.UniqueConstraint(condition=models.Q(('status', 'Pending')), fields=('order',), name='one_pending_request_per_order')],
            },
        ),
    ]
