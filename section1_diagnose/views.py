
from django.http import JsonResponse
from django.db.models import Count, Sum, Prefetch
from .models import Author, Order

# BROKEN VIEW (N+1 query problem)
def orders_broken(request):
    """
    BROKEN: This view triggers an N+1 query.
    For each author, Django issues a separate SELECT to fetch their orders.
    With 200+ authors this causes 200+ queries.
    """
    authors = Author.objects.all()  # 1 query
    data = []
    for author in authors:
        # N+1: each iteration hits the DB again for author.orders.all()
        orders = author.orders.filter(status='shipped')  # 1 query per author
        data.append({
            'author': author.name,
            'shipped_count': orders.count(),
            'total': str(sum(o.total_amount for o in orders)),
        })
    return JsonResponse({'authors': data})

# FIXED VIEW (select_related / prefetch_related)
def orders_fixed(request):
    """
    FIXED: Uses prefetch_related with a filtered Prefetch object.
    Django issues exactly 2 SQL queries regardless of author count:
      1. SELECT * FROM author
      2. SELECT * FROM order WHERE status='shipped' AND author_id IN (...)
    The ORM then joins results in Python memory.
    """
    shipped_orders = Prefetch(
        'orders',
        queryset=Order.objects.filter(status='shipped'),
        to_attr='shipped_orders',
    )
    authors = Author.objects.prefetch_related(shipped_orders)
    data = []
    for author in authors:
        data.append({
            'author': author.name,
            'shipped_count': len(author.shipped_orders),
            'total': str(sum(o.total_amount for o in author.shipped_orders)),
        })
    return JsonResponse({'authors': data})
