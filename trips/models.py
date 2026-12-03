from django.db import models

class FuelStation(models.Model):
    external_key = models.CharField(
        max_length=255,
        unique=True,
        help_text="Clave normalizada unica para hacer la importacion idempotente"
    )
    name = models.CharField(max_length=255)
    address = models.CharField(max_length=255, blank=True)
    city = models.CharField(max_length=100, blank=True)
    state = models.CharField(max_length=50, blank=True)
    price_per_gallon = models.DecimalField(max_digits=6, decimal_places=3)
    
    latitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True, db_index=True)
    longitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True, db_index=True)
    geocoded = models.BooleanField(default=False, db_index=True)
    
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    
    geocode_attempts = models.PositiveIntegerField(default=0, db_index=True)
    last_geocode_attempt_at = models.DateTimeField(null=True, blank=True)
    
    class Meta:
        indexes = [
            models.Index(fields=["latitude", "longitude"]),
        ]
        ordering = ["id"]
        
    def __str__(self) -> str:
        return f"{self.name}, ({self.city}), ({self.state}) - ${self.price_per_gallon}"