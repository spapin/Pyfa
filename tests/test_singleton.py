"""Shared service instances can be swapped in tests (utils/singleton.py)."""
from service.fit import Fit as FitService
from service.market import Market
from utils.singleton import Singleton


class Thing(Singleton):
    pass


class SubThing(Thing):
    pass


def test_get_instance_is_shared_and_lazy():
    Thing.resetInstance()
    first = Thing.getInstance()
    assert Thing.getInstance() is first
    Thing.resetInstance()
    assert Thing.getInstance() is not first


def test_subclasses_have_own_instance():
    assert SubThing.getInstance() is not Thing.getInstance()
    assert isinstance(SubThing.getInstance(), SubThing)


def test_override_swaps_service_and_restores_it():
    real = Market.getInstance()

    class FakeMarket:
        def getItem(self, identity, *args, **kwargs):
            return 'fake item {}'.format(identity)

    fake = FakeMarket()
    with Market.override(fake):
        assert Market.getInstance() is fake
        assert Market.getInstance().getItem(587) == 'fake item 587'
    assert Market.getInstance() is real


def test_services_are_singletons():
    assert FitService.getInstance() is FitService.getInstance()
