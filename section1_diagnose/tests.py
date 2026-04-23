
from django.test import TestCase, RequestFactory
from django.urls import reverse
from .models import Author, Order
from decimal import Decimal

class NPlus1QueryTest(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        for i in range(5):
            author = Author.objects.create(name=f'Author {i}', email=f'a{i}@test.com')
            Order.objects.create(author=author, product_name='Widget', status='shipped', total_amount=Decimal('9.99'))
            Order.objects.create(author=author, product_name='Gadget', status='pending', total_amount=Decimal('4.99'))

    def test_broken_view_n_plus_1(self):
        from django.test.utils import CaptureQueriesContext
        from django.db import connection
        from .views import orders_broken
        req = self.factory.get('/s1/broken/')
        with CaptureQueriesContext(connection) as ctx:
            orders_broken(req)
        # With 5 authors: 1 (authors) + 5 (orders per author) + 5 (count) = >5 queries
        self.assertGreater(len(ctx.captured_queries), 5)

    def test_fixed_view_constant_queries(self):
        from django.test.utils import CaptureQueriesContext
        from django.db import connection
        from .views import orders_fixed
        req = self.factory.get('/s1/fixed/')
        with CaptureQueriesContext(connection) as ctx:
            orders_fixed(req)
        # Prefetch_related: exactly 2 queries regardless of author count
        self.assertEqual(len(ctx.captured_queries), 2)

    def test_fixed_view_returns_correct_data(self):
        from .views import orders_fixed
        req = self.factory.get('/s1/fixed/')
        import json
        response = orders_fixed(req)
        data = json.loads(response.content)
        self.assertEqual(len(data['authors']), 5)
        for author_data in data['authors']:
            self.assertEqual(author_data['shipped_count'], 1)
