"""Venue data model for EventHub mobile client (BR-2.1)."""


class Venue:
    """Salon veri modeli."""

    def __init__(
        self,
        id: int,
        name: str,
        address: str,
        capacity: int,
    ):
        self.id = id
        self.name = name
        self.address = address
        self.capacity = capacity

    def __str__(self) -> str:
        return (
            f"Venue(id={self.id}, name='{self.name}', capacity={self.capacity})"
        )
