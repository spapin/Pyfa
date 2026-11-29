"""
Shared service instances (plans/layering-cleanup.md phase 6).

Services keep their `X.getInstance()` accessor, but the instance can be swapped in tests:

    with Market.override(fakeMarket):
        ...  # every Market.getInstance() returns fakeMarket here

New code should still prefer taking collaborators as constructor arguments over calling getInstance().
"""
from contextlib import contextmanager


class Singleton:

    @classmethod
    def getInstance(cls):
        """Shared instance of this exact class (subclasses get their own), created on first use"""
        instance = cls.__dict__.get('_sharedInstance')
        if instance is None:
            instance = cls()
            cls._sharedInstance = instance
        return instance

    @classmethod
    @contextmanager
    def override(cls, instance):
        """Make getInstance() return `instance` within the block"""
        previous = cls.__dict__.get('_sharedInstance')
        cls._sharedInstance = instance
        try:
            yield instance
        finally:
            cls._sharedInstance = previous

    @classmethod
    def resetInstance(cls):
        """Drop the shared instance; next getInstance() creates a fresh one"""
        cls._sharedInstance = None
