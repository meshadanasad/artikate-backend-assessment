
from django.test import TestCase
from decimal import Decimal
from .models import Tenant, Order, set_current_tenant, _current_tenant

class TenantIsolationTest(TestCase):
    def setUp(self):
        self.tenant_a = Tenant.objects.create(name='Acme', subdomain='acme', schema_name='acme')
        self.tenant_b = Tenant.objects.create(name='Beta', subdomain='beta', schema_name='beta')
        # Create orders for each tenant using unscoped manager
        Order.unscoped.create(tenant=self.tenant_a, product_name='Widget A', amount=Decimal('10.00'))
        Order.unscoped.create(tenant=self.tenant_a, product_name='Widget A2', amount=Decimal('20.00'))
        Order.unscoped.create(tenant=self.tenant_b, product_name='Widget B', amount=Decimal('30.00'))

    def tearDown(self):
        token = _current_tenant.set(None)

    def test_tenant_a_cannot_access_tenant_b_data(self):
        """Tenant A sees only their own orders."""
        set_current_tenant(self.tenant_a)
        orders = Order.objects.all()
        self.assertEqual(orders.count(), 2)
        for order in orders:
            self.assertEqual(order.tenant, self.tenant_a)

    def test_tenant_b_cannot_access_tenant_a_data(self):
        """Tenant B sees only their own orders."""
        set_current_tenant(self.tenant_b)
        orders = Order.objects.all()
        self.assertEqual(orders.count(), 1)
        self.assertEqual(orders.first().tenant, self.tenant_b)

    def test_objects_all_does_not_bypass_scoping(self):
        """Calling .objects.all() without tenant context returns no data."""
        # No tenant set - should return empty queryset (fail closed)
        _current_tenant.set(None)
        orders = Order.objects.all()
        self.assertEqual(orders.count(), 0)

    def test_cross_tenant_get_raises_or_returns_empty(self):
        """Tenant A cannot fetch Tenant B's order by ID."""
        set_current_tenant(self.tenant_b)
        b_order = Order.objects.first()

        set_current_tenant(self.tenant_a)
        # Tenant A tries to get Tenant B's order by pk
        try:
            result = Order.objects.get(pk=b_order.pk)
            self.fail('Should not be able to access other tenant data')
        except Order.DoesNotExist:
            pass  # correct behaviour

    def test_unscoped_manager_bypasses_for_admin(self):
        """The unscoped manager sees all records (for admin/migrations only)."""
        _current_tenant.set(None)
        total = Order.unscoped.count()
        self.assertEqual(total, 3)
