from django.db import models
from django.contrib.auth.models import User

#these models give our agents to think and act

class Product(models.Model):
    name = models.CharField(max_length=255)
    description = models.TextField(blank=True)
    price = models.DecimalField(max_digits=10, decimal_places=2)
    category = models.CharField(max_length=100)
    in_stock = models.BooleanField(default=True)


    def __str__(self):
        return self.name


class Order(models.Model):

    STATUS_CHOICES = [
        ("pending", "Pending"),
        ("dispatched", "Dispatched"),
        ("delivered", "Delivered"),
        ("cancelled", "Cancelled"),
    ]
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="orders")
    product = models.ForeignKey(Product, on_delete=models.SET_NULL, null=True, related_name="orders")
    product_name = models.CharField(max_length=255)   #snapshot of order
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default="pending")
    carrier = models.CharField(max_length=100, blank=True)  #delivery company deliver this order
    tracking_number = models.CharField(max_length=100, blank=True)
    delivery = models.CharField(max_length=100, blank=True)
    created_at = models.DateTimeField() #in realtime we can use (auto_now_add=True) automatically set to current time
    updated_at = models.DateTimeField(auto_now=True, null=True)


    def __str__(self):
        return f"Order #{self.id} - {self.product_name} ({self.status})"   #string rep of order  model
    
class RefundRequest(models.Model):
    STATUS_CHOICES = [
            ("pending", "Pending"),
            ("approved", "Approved"),
            ("denied", "Denied"),
    ]
     
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="refund_request")
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="refund_requests")
    reason = models.TextField()
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='pending')
    created_at = models.DateTimeField()

    def __str__(self):
        return f"refund for order #{self.order.id} - {self.status}"