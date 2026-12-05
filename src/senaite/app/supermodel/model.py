# -*- coding: utf-8 -*-
#
# This file is part of SENAITE.APP.SUPERMODEL.
#
# SENAITE.APP.SUPERMODEL is free software: you can redistribute it and/or
# modify it under the terms of the GNU General Public License as published by
# the Free Software Foundation, version 2.
#
# This program is distributed in the hope that it will be useful, but WITHOUT
# ANY WARRANTY; without even the implied warranty of MERCHANTABILITY or FITNESS
# FOR A PARTICULAR PURPOSE. See the GNU General Public License for more
# details.
#
# You should have received a copy of the GNU General Public License along with
# this program; if not, write to the Free Software Foundation, Inc., 51
# Franklin Street, Fifth Floor, Boston, MA 02110-1301 USA.
#
# Copyright 2018-2025 by it's authors.
# Some rights reserved, see README and LICENSE.

import json

import six

import Missing
from bika.lims import api
from bika.lims.interfaces.field import IUIDReferenceField as IATUIDReference
from DateTime import DateTime
from plone.app.textfield.value import RichTextValue
from Products.CMFPlone.utils import safe_callable
from Products.CMFPlone.utils import safe_hasattr
from Products.ZCatalog.Lazy import LazyMap
from senaite.app.supermodel import logger
from senaite.app.supermodel.decorators import returns_super_model
from senaite.app.supermodel.interfaces import ISuperModel
from senaite.core.catalog import AUDITLOG_CATALOG
from senaite.core.interfaces import ISenaiteCatalog
from senaite.core.schema import IUIDReferenceField as IDXUIDReference
from zope.interface import implementer


_marker = object()
_no_brain = object()
_no_instance = object()

IGNORE_CATALOGS = [AUDITLOG_CATALOG]

# Ignore irrelevant fields coming from Archetypes Extensible Metadata
# -> if required, these fields have to be fetched from the instance itself
IGNORE_SCHEMA_FIELDS = [
    "allowDiscussion",  # avoid deprecation message when accessing the field
    "contributors",
    "creators",
    "expirationDate",
    "language",
    "location",
    "rights",
    "subject",
]


@implementer(ISuperModel)
class SuperModel(object):
    """Generic wrapper for content objects

    This wrapper exposes the schema fields of the wrapped content object as
    attributes. The schema field values are looked up by their accessors and
    cached. Reference fields return the UIDs of the referenced objects, which
    are wrapped into a `SuperModel` as well.

    Attributes that are not schema fields are looked up on the instance
    first and on the catalog brain of the primary catalog last. These values
    are returned unprocessed and are not cached.

    Note: Adapter lookup is done by `portal_type` name, e.g.:

    >>> portal_type = api.get_portal_type(self.context)
    >>> adapter = queryAdapter(uid, ISuperModel, name=portal_type)
    """

    # Class level defaults for the internal attributes. They are looked up
    # when the instance was not (fully) initialized, e.g. when `__init__`
    # raised or the object was created via `copy` or `pickle`. Without them,
    # `__getattr__` would be called and recurse endlessly.
    _brain = None
    _catalog = None
    _data = None
    _fields = None
    _instance = None
    _temporary = None
    _uid = None

    def __init__(self, thing):
        # internal cache
        self._data = {}
        # schema fields of the instance, looked up on first access
        self._fields = None

        # Type based initializers
        if isinstance(thing, six.string_types) and thing == "0":
            self.init_with_instance(api.get_portal())
        elif api.is_uid(thing):
            self.init_with_uid(thing)
        elif api.is_brain(thing):
            self.init_with_brain(thing)
        elif ISuperModel.providedBy(thing):
            # needs to be checked before `api.is_object`, which is also True
            # for SuperModels
            self.init_with_supermodel(thing)
        elif api.is_object(thing):
            self.init_with_instance(thing)
        else:
            raise TypeError(
                "Can not initialize a SuperModel with '{}'".format(
                    repr(thing)))

    def init_with_uid(self, uid):
        """Initialize with an UID
        """
        self._brain = None
        self._catalog = None
        self._instance = None
        self._uid = uid
        self._temporary = None

    def init_with_brain(self, brain):
        """Initialize with a catalog brain
        """
        self._brain = brain
        self._catalog = None
        self._instance = None
        self._uid = api.get_uid(brain)
        self._temporary = None

    def init_with_supermodel(self, model):
        """Initialize with another SuperModel

        Reuses the brain, catalog and instance the other model already
        fetched, without waking up the object.
        """
        self._brain = model._brain
        self._catalog = model._catalog
        self._instance = model._instance
        self._uid = model.uid
        self._temporary = model._temporary

    def init_with_instance(self, instance):
        """Initialize with an instance object
        """
        self._brain = None
        self._catalog = None
        self._instance = instance
        self._uid = api.get_uid(instance)
        self._temporary = None

    def is_temporary(self, instance=None):
        """Check if the object is temporary / in initialization

        :param instance: Object to check, defaults to the wrapped instance
        :returns: True if the object is temporary, otherwise False
        """
        if instance is None:
            instance = self.instance
        if self._temporary is None:
            self._temporary = api.is_temporary(instance)
        return self._temporary

    def __repr__(self):
        return "<{}:UID({})>".format(
            self.__class__.__name__, self.uid)

    def __str__(self):
        return self.uid

    def __hash__(self):
        return hash(self.uid)

    def __eq__(self, other):
        if not ISuperModel.providedBy(other):
            return NotImplemented
        return self.uid == other.uid

    def __ne__(self, other):
        # Python 2 does not derive `!=` from `__eq__`
        equal = self.__eq__(other)
        if equal is NotImplemented:
            return equal
        return not equal

    def __nonzero__(self):
        # A model is always truthy. Without this, Python falls back to
        # `__len__`, which wakes up the object to count its schema fields.
        # Use `is_valid` to check whether the wrapped object exists.
        return True

    # Python 3
    __bool__ = __nonzero__

    def __getitem__(self, key):
        value = self._get_or_marker(key)
        if value is not _marker:
            return value
        raise KeyError(key)

    def __getattr__(self, name):
        # tab completion in pdbpp
        if name == "__members__":
            return self.keys()
        # private and special names are never looked up on the wrapped
        # object, otherwise probes like `hasattr(model, "__html__")` would
        # wake up the instance
        if name.startswith("_"):
            raise AttributeError(name)
        # A property of a subclass raised an AttributeError. Evaluate it
        # again to raise the original error instead of returning a schema
        # field or attribute of the instance with the same name.
        descriptor = getattr(type(self), name, None)
        if isinstance(descriptor, property):
            return descriptor.__get__(self, type(self))
        value = self._get_or_marker(name)
        if value is not _marker:
            return value
        raise AttributeError(name)

    def _get_or_marker(self, name):
        """Returns the value for the given name or `_marker` if not found

        Also returns `_marker` if the wrapped object does not exist, so that
        attribute and item access raise `AttributeError` and `KeyError` and
        e.g. `getattr` with a default works for dangling references.
        """
        try:
            return self.get(name, _marker)
        except api.APIError:
            if self.is_valid():
                raise
            return _marker

    def __len__(self):
        return len(self.keys())

    def __iter__(self):
        for k in self.keys():
            yield k

    def keys(self):
        fields = self._get_fields().keys()
        keys = []
        for field in fields:
            if field.startswith("_"):
                continue
            if field in IGNORE_SCHEMA_FIELDS:
                continue
            keys.append(field)
        return keys

    def iteritems(self):
        for k in self:
            yield (k, self[k])

    def iterkeys(self):
        return self.__iter__()

    def values(self):
        return [self[key] for key in self]

    def items(self):
        return list(self.iteritems())

    def _get_fields(self):
        """Returns the schema fields of the instance

        The fields are looked up once, because computing them is expensive,
        e.g. for schema extended or behavior based content types.
        """
        if self._fields is None:
            self._fields = api.get_fields(self.instance)
        return self._fields

    def get_field(self, name, default=None):
        """Returns the instance's field that matches for the given name
        """
        try:
            fields = self._get_fields()
        except api.APIError:
            return default

        field = fields.get(name)
        if field is not None:
            return field

        return default

    def is_raw_uids_field(self, field):
        """Returns whether the field stores UIDs internally that can be
        retrieved by calling getRaw
        """
        if IATUIDReference.providedBy(field):
            # AT-specific UIDReferenceField
            return True
        if IDXUIDReference.providedBy(field):
            # DX-specific UIDReferenceField
            return True
        return False

    def get_field_value(self, name, default=None):
        """Returns the value for the given name and current instance
        """
        # These are special "fields" that are widely accessed in lowercase,
        # but we always need to rely on the capitalized function
        if name in ["title", "description"]:
            func = getattr(self.instance, name.capitalize(), None)
            return func() if func else default

        # if a reference field, rely on raw data to get UIDs directly
        field = self.get_field(name)
        if self.is_raw_uids_field(field):
            accessor_name = "getRaw{}".format(name)
            accessor = getattr(self.instance, accessor_name, _marker)
            if accessor is not _marker:
                return accessor()

        # always give priority to getters regardless of type
        accessor_name = "get{}".format(name)
        accessor = getattr(self.instance, accessor_name, _marker)
        if accessor is not _marker:
            return accessor()

        # rely on the fields
        if field is not None:
            return field.get(self.instance)

        return default

    def get(self, name, default=None):
        # Return the cached value immediately
        value = self.data.get(name, _marker)
        if value is not _marker:
            return value

        # Try first to lookup the field value from the instance
        value = self.get_field_value(name, default=_marker)

        if value is _marker:
            # expose non-private members of the instance/brain to have access
            # to e.g. self.absolute_url (function object) or self.review_state
            if name.startswith("_"):
                return default

            # check if the instance contains this attribute
            instance = self.instance
            instance_value = getattr(instance, name, _marker)
            if instance_value is not _marker:
                return instance_value

            # check if the brain contains this attribute
            brain = self.brain
            # NOTE: we might get no brain here if the object is temporary,
            #       e.g. during initialization!
            if brain:
                brain_value = getattr(brain, name, _marker)
                if brain_value is not _marker:
                    return brain_value

            return default

        # Process value for publication
        value = self.process_value(value)

        # Store value in the internal data dict
        self.data[name] = value

        return value

    def process_value(self, value):
        """Process publication value
        """
        # UID -> SuperModel
        if api.is_uid(value):
            # Do not process "0" as the portal object
            # -> Side effect in specifications when the value is "0"
            if value == "0":
                return "0"
            return self.to_super_model(value)
        elif value is Missing.Value:
            return None
        # Content -> SuperModel
        elif api.is_object(value):
            return self.to_super_model(value)
        # String -> native string (UTF-8 encoded in Python 2)
        elif isinstance(value, six.string_types):
            return six.ensure_str(value)
        # DateTime -> DateTime
        elif isinstance(value, DateTime):
            return value
        # Process list values
        elif isinstance(value, (LazyMap, list, tuple)):
            return [self.process_value(item) for item in value]
        # Process dict values
        elif isinstance(value, (dict)):
            return {k: self.process_value(v) for k, v in six.iteritems(value)}
        # Process function
        elif safe_callable(value):
            return self.process_value(value())
        # Always return the unprocessed value last
        return value

    @property
    def uid(self):
        """UID of the wrapped object
        """
        return self._uid

    @property
    def data(self):
        """Internal data cache
        """
        if not isinstance(self._data, dict):
            self._data = {}
        return self._data

    @property
    def instance(self):
        """Content instance of the wrapped object
        """
        if self._instance is None:
            logger.debug("SuperModel::instance: *Wakup object*")
            brain = self._brain
            if brain is None or brain is _no_brain:
                # Wake up the object via the UID catalog, which needs one
                # query instead of two for the primary catalog brain. This
                # also finds objects that are not indexed in their primary
                # catalog. Set a marker if the object does not exist to
                # avoid multiple lookups.
                self._instance = api.get_object_by_uid(
                    self.uid, default=_no_instance)
            else:
                self._instance = api.get_object(brain)

        if self._instance is _no_instance:
            raise api.APIError("No object found for UID {}".format(self.uid))

        return self._instance

    @property
    def brain(self):
        """Catalog brain of the wrapped object
        """
        if self._brain is None:
            try:
                logger.debug("SuperModel::brain: *Fetch catalog brain*")
                self._brain = self.get_brain_by_uid(self.uid)
            except ValueError as exc:
                logger.warning(exc)
                # set to marker object to avoid multiple lookups
                self._brain = _no_brain

        if self._brain is _no_brain:
            return None

        return self._brain

    @property
    def catalog(self):
        """Primary registered catalog for the wrapped portal type
        """
        if self._catalog is None:
            logger.debug("SuperModel::catalog: *Fetch catalog*")
            # use the instance if it is already loaded to avoid a brain lookup
            obj = self._instance
            if obj is None:
                obj = self.brain
            self._catalog = self.get_catalog_for(obj)
        return self._catalog

    def get_catalog_for(self, brain_or_object, default="uid_catalog"):
        """Return the primary catalog for the given brain or object
        """
        if not api.is_object(brain_or_object):
            return api.get_tool(default)

        # Lookup the catalogs by portal_type, because passing in a brain
        # would wake up the object
        portal_type = api.get_portal_type(brain_or_object)
        catalogs = api.get_catalogs_for(portal_type)

        # filter out auditlog catalog
        catalogs = [cat for cat in catalogs if cat.id not in IGNORE_CATALOGS]

        # return default catalog when empty
        if not catalogs:
            return api.get_tool(default)

        # prefer senaite catalogs over any other ones
        for catalog in catalogs:
            if ISenaiteCatalog.providedBy(catalog):
                return catalog

        return catalogs[0]

    def get_brain_by_uid(self, uid):
        """Lookup brain from the right catalog
        """
        if uid == "0":
            return api.get_portal()

        # ensure we have the primary catalog. If the instance is already
        # loaded, the catalog property gets it from there
        if self._catalog is None and self._instance is None:
            brain = api.get_brain_by_uid(uid, default=_marker)
            if brain is _marker:
                raise ValueError("No object found for UID '{}'".format(uid))
            # Retrieve the first registered catalog for the brain
            self._catalog = self.get_catalog_for(brain)

        # Fetch the brain with the primary catalog
        results = self.catalog({"UID": uid})
        if not results:
            raise ValueError("No results found for UID '{}'".format(uid))
        if len(results) != 1:
            raise ValueError("Found more than one object for UID '{}'"
                             .format(uid))
        return results[0]

    @returns_super_model
    def to_super_model(self, thing):
        """Wraps an object into a Super Model
        """
        if api.is_uid(thing):
            return SuperModel(thing)
        if not api.is_object(thing):
            raise TypeError("Expected a portal object, got '{}'"
                            .format(type(thing)))
        return thing

    def is_valid(self):
        """Checks if the wrapped object exists

        :returns: True if the object exists, otherwise False
        """
        if self.brain is not None:
            return True
        try:
            return self.instance is not None
        except api.APIError:
            return False

    def stringify(self, value):
        """Convert value to string

        This method is used to generate a simple JSON representation of the
        object (without dereferencing objects etc.)
        """
        # SuperModel -> UID
        if ISuperModel.providedBy(value):
            return str(value)
        # Catalog Missing.Value -> ""
        elif value is Missing.Value:
            return ""
        # DateTime -> ISO8601 format
        elif isinstance(value, (DateTime)):
            return value.ISO8601()
        # RichTextValue -> raw text, its str() is only a hint message
        elif isinstance(value, RichTextValue):
            return six.ensure_str(value.raw or "")
        # Image/Files -> filename
        elif safe_hasattr(value, "filename"):
            return value.filename
        # Dict -> convert_value_to_string
        elif isinstance(value, dict):
            return {k: self.stringify(v) for k, v in six.iteritems(value)}
        # List -> convert_value_to_string
        elif isinstance(value, (list, tuple, LazyMap)):
            return [self.stringify(item) for item in value]
        # Callables
        elif safe_callable(value):
            return self.stringify(value())
        elif isinstance(value, six.string_types):
            value = six.ensure_str(value)
        try:
            return str(value)
        except (AttributeError, TypeError, ValueError):
            logger.warning("Could not convert {!r} to string".format(value))
            return None

    def to_dict(self, converter=None):
        """Returns a copy dict of the current object

        If a converter function is given, pass each value to it.
        Per default the values are converted by `self.stringify`.
        """
        if converter is None:
            converter = self.stringify
        out = dict()
        for k, v in self.iteritems():
            out[k] = converter(v)
        return out

    def to_json(self):
        """Returns a JSON representation of the current object
        """
        return json.dumps(self.to_dict())

    def flush(self):
        """Flush the internal caches

        Resets the cached values and schema fields, and allows to look up
        a brain or an object again that was not found before.
        """
        self._data = {}
        self._fields = None
        if self._brain is _no_brain:
            self._brain = None
        if self._instance is _no_instance:
            self._instance = None

    def __copy__(self):
        """Returns a shallow copy with its own value cache
        """
        clone = self.__class__.__new__(self.__class__)
        clone.__dict__.update(self.__dict__)
        clone._data = dict(self.data)
        return clone
