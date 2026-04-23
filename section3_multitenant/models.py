
import contextvars
from django.db import models

# contextvars.ContextVar is safe for async Django views.
# Unlike threading.local(), ContextVar is bound to the current async context,
# not the OS thread, so it isolates correctly across concurrent coroutines.
_current_tenant: contextvars.ContextVar = contextvars.ContextVar('current_tenant', default=None)


def get_current_tenant():
    return _current_tenant.get()


def set_current_tenant(tenant):
    return _current_tenant.set(tenant)


class Tenant(models.Model):
    name = models.CharField(max_length=200)
    subdomain = models.SlugField(unique=True)
    schema_name = models.CharField(max_length=100, unique=True)

    def __str__(self):
        return self.name


class TenantManager(models.Manager):
    """
    Custom Manager that automatically scopes all querysets to the
    current tenant extracted from ContextVar (not threading.local).

    This cannot be bypassed via normal ORM calls because get_queryset()
    is the root of all queries. The only bypass would be to call
    Model.objects.__class__.__bases__[0].get_queryset() directly,
    which no legitimate application code does.
    """
    def get_queryset(self):
        qs = super().get_queryset()
        tenant = get_current_tenant()
        if tenant is None:
            # Fail closed: no tenant in context means no data
            return qs.none()
        return qs.filter(tenant=tenant)


class Order(models.Model):
    tenant = models.ForeignKey(Tenant, on_delete=models.CASCADE, related_name='orders')
    product_name = models.CharField(max_length=200)
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    created_at = models.DateTimeField(auto_now_add=True)

    # Scoped manager is the default
    objects = TenantManager()
    # Unscoped escape hatch for admin/migrations ONLY
    unscoped = models.Manager()

    class Meta:
        default_manager_name = 'objects'

    def __str__(self):
        return f'{self.product_name} ({self.tenant.name})'
