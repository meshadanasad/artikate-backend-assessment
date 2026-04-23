
from django.db import models

class Author(models.Model):
    name = models.CharField(max_length=200)
    email = models.EmailField(unique=True)

    class Meta:
        indexes = [models.Index(fields=['email'])]

    def __str__(self):
        return self.name

class Order(models.Model):
    STATUS_CHOICES = [('pending','Pending'),('shipped','Shipped'),('delivered','Delivered')]
    author = models.ForeignKey(Author, on_delete=models.CASCADE, related_name='orders')
    product_name = models.CharField(max_length=200)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='pending', db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    total_amount = models.DecimalField(max_digits=10, decimal_places=2)

    class Meta:
        indexes = [
            models.Index(fields=['author', 'status']),
            models.Index(fields=['created_at']),
        ]

    def __str__(self):
        return f'{self.product_name} - {self.author.name}'
