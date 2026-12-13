SENAITE.APP.SUPERMODEL
=======================

The SENAITE SUPERMODEL is a content wrapper for objects and catalog brains in
SENAITE and provides a unified dictionary interface to access the schema fields,
methods and metadata.

Running this test from the buildout directory::

    bin/test test_doctests -t SUPERMODEL


Introduction
------------

The purpose of this SUPERMODEL is to help coders to access the data from content
objects. Field values are fetched once and cached, and referenced objects are
wrapped into a `SuperModel` again, so that they can be traversed directly, e.g.
`supermodel.Client.Name`.


Test Setup
----------

Needed Imports:

    >>> import transaction
    >>> from DateTime import DateTime
    >>> from bika.lims import api
    >>> from bika.lims.utils.analysisrequest import create_analysisrequest
    >>> from bika.lims.workflow import doActionFor as do_action_for
    >>> from plone.app.testing import TEST_USER_ID
    >>> from plone.app.testing import TEST_USER_PASSWORD
    >>> from plone.app.testing import setRoles
    >>> from senaite.app.supermodel import SuperModel

Functional Helpers:

    >>> def start_server():
    ...     from Testing.ZopeTestCase.utils import startZServer
    ...     ip, port = startZServer()
    ...     return "http://{}:{}/{}".format(ip, port, portal.id)

    >>> def new_sample(services):
    ...     values = {
    ...         "Client": client.UID(),
    ...         "Contact": contact.UID(),
    ...         "DateSampled": date_now,
    ...         "SampleType": sampletype.UID()}
    ...     service_uids = map(api.get_uid, services)
    ...     sample = create_analysisrequest(client, request, values, service_uids)
    ...     transaction.commit()
    ...     return sample

    >>> def get_analysis(sample, id):
    ...     ans = sample.getAnalyses(getId=id, full_objects=True)
    ...     if len(ans) != 1:
    ...         return None
    ...     return ans[0]


Environment Setup
-----------------

Setup the testing environment:

    >>> portal = self.portal
    >>> request = self.request
    >>> bika_setup = portal.bika_setup
    >>> setup = portal.setup
    >>> date_now = DateTime().strftime("%Y-%m-%d")
    >>> date_future = (DateTime() + 5).strftime("%Y-%m-%d")
    >>> setRoles(portal, TEST_USER_ID, ['LabManager', ])
    >>> user = api.get_current_user()


LIMS Setup
----------

Setup the Lab for testing:

    >>> bika_setup.setSelfVerificationEnabled(True)
    >>> analysisservices = bika_setup.bika_analysisservices
    >>> client = api.create(portal.clients, "Client", title="Happy Hills", ClientID="HH")
    >>> contact = api.create(client, "Contact", Firstname="Rita", Lastname="Mohale")
    >>> labcontact = api.create(bika_setup.bika_labcontacts, "LabContact", Firstname="Lab", Lastname="Manager")
    >>> department = api.create(setup.departments, "Department", title="Chemistry", manager=labcontact)
    >>> sampletype = api.create(setup.sampletypes, "SampleType", title="Water", Prefix="Water")


Content Setup
-------------

Create some Analysis Services with unique Keywords:

    >>> Ca = api.create(analysisservices, "AnalysisService", title="Calcium", Keyword="Ca")
    >>> Mg = api.create(analysisservices, "AnalysisService", title="Magnesium", Keyword="Mg")
    >>> Cu = api.create(analysisservices, "AnalysisService", title="Copper", Keyword="Cu")
    >>> Fe = api.create(analysisservices, "AnalysisService", title="Iron", Keyword="Fe")
    >>> Au = api.create(analysisservices, "AnalysisService", title="Aurum", Keyword="Au")

Create a new Sample:

    >>> sample = new_sample([Cu, Fe, Au])

Get the contained Analyses:

    >>> cu = get_analysis(sample, Cu.getKeyword())
    >>> fe = get_analysis(sample, Fe.getKeyword())
    >>> au = get_analysis(sample, Au.getKeyword())


SuperModel
----------

Now we can simply create a new `SuperModel` instance by passing in the Unique ID
(UID) of a content object, a catalog brain or an instance object.

Now a `SuperModel` can be instantiated via the UID::

    >>> uid = api.get_uid(client)
    >>> supermodel1 = SuperModel(uid)

It can be also instantiated via a catalog brain::

    >>> brain = api.get_brain_by_uid(uid)
    >>> supermodel2 = SuperModel(brain)

And it can be instantiated with the content object directly::

    >>> supermodel3 = SuperModel(client)

All of them create new `SuperModel` instances for us::

    >>> supermodel1
    <SuperModel:UID(...)>

    >>> supermodel2
    <SuperModel:UID(...)>

    >>> supermodel3
    <SuperModel:UID(...)>

All of them should be equal::

    >>> supermodel1 == supermodel2 == supermodel3
    True

We have now full access to the `Client` schema::

    >>> supermodel1.Name
    'Happy Hills'

    >>> supermodel1.ClientID
    'HH'

And the `Client` instance as well as the catalog brain of the primary registered
catalog are lazily fetched::

    >>> supermodel1.instance
    <Client at /plone/clients/client-1>

    >>> supermodel1.brain
    <Products.ZCatalog.Catalog.mybrains object at ...>

Attributes that are not provided by the object are looked up in the catalog
metadata::

    >>> supermodel1.review_state
    'active'

It is also possible to call member functions directly::

    >>> supermodel1.getPhysicalPath()
    ('', 'plone', 'clients', 'client-1')


SuperModel Interface
--------------------

A `SuperModel` provides more or less the same interface as a standard Python dictionary.

    >>> supermodel = SuperModel(sample)

The `keys` method returns all schema fields of the model:

    >>> set(supermodel.keys()).issuperset(["SampleType", "Sampler"])
    True

The `values` method returns the values of the fields:

    >>> supermodel.values()
    [...]

The `get` method allows to retrieve a named value:

    >>> supermodel.get("title")
    'Water-0001'


Lazy Loading
------------

The `SuperModel` retrieves the brain/object only if it is requested:

    >>> supermodel = SuperModel(sample.UID())

Accessing the `brain` property fetches the brain from the right catalog:

    >>> supermodel._brain is None
    True

    >>> supermodel.brain
    <Products.ZCatalog.Catalog.mybrains object at ...>

    >>> supermodel._brain is supermodel.brain
    True

The catalog is automatically set to the primary registered catalog of the ArchetypeTool:

    >>> supermodel.catalog
    <SampleCatalog at /plone/senaite_catalog_sample>

The instance is not fetched yet:

    >>> supermodel._instance is None
    True

But as soon as we access the instance property, it will be waked up:

    >>> supermodel.instance
    <AnalysisRequest at /plone/clients/client-1/Water-0001>

    >>> supermodel._instance is supermodel.instance
    True


Cleanup
-------

A `SuperModel` does not deactivate the wrapped object when it is destroyed.
The object lives in the cache of the ZODB connection and might be used by
other code at the same time. The connection releases its cache at transaction
boundaries.

    >>> transaction.commit()
    >>> sample_uid = api.get_uid(sample)

    >>> supermodel = SuperModel(sample_uid)
    >>> supermodel.getId()
    'Water-0001'

    >>> sample._p_state
    0

    >>> del supermodel

    >>> sample._p_state
    0

Volatile attributes of the object are kept:

    >>> sample._v_supermodel = "volatile"

    >>> supermodel = SuperModel(sample_uid)
    >>> supermodel.getId()
    'Water-0001'

    >>> del supermodel

    >>> sample._v_supermodel
    'volatile'

Code that holds a reference to a mutable attribute of the object does not lose
its changes:

    >>> sample._supermodel_items = []
    >>> transaction.commit()

    >>> items = sample._supermodel_items

    >>> supermodel = SuperModel(sample_uid)
    >>> supermodel.getId()
    'Water-0001'

    >>> del supermodel

    >>> items.append("item")
    >>> sample._p_changed = True
    >>> transaction.commit()

    >>> sample._supermodel_items
    ['item']

    >>> del sample._supermodel_items
    >>> del sample._v_supermodel
    >>> transaction.commit()


Not impressed yet?
------------------

Let's give our previous created Sample super powers and wrap it into a `SuperModel`:

    >>> supermodel = SuperModel(sample)

Now we try to fetch the client from the AR::

    >>> supermodel.Client
    <SuperModel:UID(...)>

Ok, why did we get another `SuperModel` here?

A `SuperModel` gives transparent access to reference fields and makes it
therefore possible to traverse schema fields from referenced objects directly::

    >>> supermodel.Client.Name
    'Happy Hills'

Furthermore, all fields that were accessed once are internally cached. Another
fetch would therefore return the cached value instead of getting the attribute
from the database object::

    >>> supermodel.Client.data
    {'Name': 'Happy Hills'}

    >>> supermodel.Client.ClientID
    'HH'

    >>> sorted(supermodel.Client.data.items())
    [('ClientID', 'HH'), ('Name', 'Happy Hills')]

A `SuperModel` can also return all content fields as a dictionary::

    >>> data = supermodel.to_dict()

    >>> data.get("SampleTypeTitle")
    'Water'

    >>> data.get("Priority")
    '3'

Rich text values are converted to their raw text::

    >>> from plone.app.textfield.value import RichTextValue
    >>> text = RichTextValue(u"<p>Hello W\xf6rld</p>", "text/html",
    ...                      "text/x-html-safe")
    >>> supermodel.stringify(text)
    '<p>Hello W\xc3\xb6rld</p>'

    >>> supermodel.stringify(RichTextValue())
    ''


Internal Caching
----------------

Each `SuperModel` caches a once retrieved field value in an internal lookup cache:

    >>> supermodel = SuperModel(sample)

Let's change the value of the wrapped object:

    >>> sample.setCCEmails("mr.magoo@senaite.com")

Retrieving the value for the first time stores it internally:

    >>> supermodel.CCEmails
    'mr.magoo@senaite.com'

Let's change now the value:

    >>> sample.setCCEmails("hong.kong.phooey@senaite.com")

    >>> supermodel.CCEmails
    'mr.magoo@senaite.com'

Only flushing the cache will lookup the new value:

    >>> supermodel.flush()

    >>> supermodel.CCEmails
    'hong.kong.phooey@senaite.com'


Private and Special Attributes
------------------------------

Private and special attributes are never looked up on the wrapped object, so
that probing them does not wake up the instance:

    >>> supermodel = SuperModel(sample.UID())

    >>> hasattr(supermodel, "__html__")
    False

    >>> hasattr(supermodel, "_p_jar")
    False

    >>> supermodel._instance is None
    True

A `SuperModel` that was not initialized does not recurse when its internal
attributes are accessed:

    >>> uninitialized = SuperModel.__new__(SuperModel)

    >>> uninitialized
    <SuperModel:UID(None)>

    >>> uninitialized._instance is None
    True

    >>> del uninitialized

This is also the case when the initialization failed:

    >>> SuperModel("not-a-uid")
    Traceback (most recent call last):
    ...
    TypeError: Can not initialize a SuperModel with ''not-a-uid''

Copying a `SuperModel` works as well:

    >>> import copy
    >>> copy.copy(supermodel)
    <SuperModel:UID(...)>


Comparison and Truth Value
--------------------------

Models wrapping the same object are equal, and not unequal:

    >>> supermodel1 = SuperModel(sample.UID())
    >>> supermodel2 = SuperModel(sample)

    >>> supermodel1 == supermodel2
    True

    >>> supermodel1 != supermodel2
    False

Models wrapping different objects are unequal:

    >>> supermodel3 = SuperModel(client)

    >>> supermodel1 == supermodel3
    False

    >>> supermodel1 != supermodel3
    True

Comparing a model with other values does not fail:

    >>> supermodel1 == None
    False

    >>> supermodel1 != None
    True

    >>> supermodel1 == sample.UID()
    False

    >>> supermodel1 in [None, "0", supermodel2]
    True

A model is always truthy and checking it does not wake up the object:

    >>> bool(supermodel1)
    True

    >>> supermodel1._instance is None
    True

Use `is_valid` to check whether the wrapped object exists.


Unknown and Unindexed Objects
-----------------------------

A `SuperModel` can be created for a UID that does not belong to any object:

    >>> unknown = SuperModel("a" * 32)

It is not valid:

    >>> unknown.is_valid()
    False

The catalog falls back to the UID catalog:

    >>> unknown.catalog
    <UIDCatalog at /plone/uid_catalog>

Accessing the instance fails with an API error:

    >>> unknown.instance
    Traceback (most recent call last):
    ...
    APIError: No object found for UID aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa

Checking a valid model does not wake up the object:

    >>> supermodel = SuperModel(sample.UID())

    >>> supermodel.is_valid()
    True

    >>> supermodel._instance is None
    True

An object that is missing in its primary catalog is still found via the UID
catalog:

    >>> sample_catalog = api.get_tool("senaite_catalog_sample")
    >>> sample_path = api.get_path(sample)
    >>> sample_catalog.uncatalog_object(sample_path)

    >>> unindexed = SuperModel(sample.UID())

    >>> unindexed.brain is None
    True

    >>> unindexed.instance
    <AnalysisRequest at /plone/clients/client-1/Water-0001>

    >>> unindexed.is_valid()
    True

    >>> unindexed.getId()
    'Water-0001'

Restore the catalog entry:

    >>> sample_catalog.catalog_object(sample, sample_path)


Lazy Initialization
-------------------

Creating a `SuperModel` does not wake up the object, neither with a catalog
brain nor with a UID:

    >>> sample_uid = api.get_uid(sample)
    >>> sample_brain = api.get_brain_by_uid(sample_uid)
    >>> transaction.commit()
    >>> sample._p_deactivate()

    >>> supermodel = SuperModel(sample_brain)

    >>> sample._p_state
    -1

Also looking up the primary catalog and the catalog brain keeps the object
asleep:

    >>> supermodel.catalog
    <SampleCatalog at /plone/senaite_catalog_sample>

    >>> sample._p_deactivate()
    >>> supermodel = SuperModel(sample_uid)

    >>> supermodel.brain
    <Products.ZCatalog.Catalog.mybrains object at ...>

    >>> supermodel.catalog
    <SampleCatalog at /plone/senaite_catalog_sample>

    >>> sample._p_state
    -1

A `SuperModel` created with an instance looks up the catalog and the temporary
state only when they are needed:

    >>> supermodel = SuperModel(sample)

    >>> supermodel._catalog is None
    True

    >>> supermodel._temporary is None
    True

    >>> supermodel.catalog
    <SampleCatalog at /plone/senaite_catalog_sample>

    >>> supermodel.is_temporary(sample)
    False

The schema fields are looked up once and reused for further field accesses:

    >>> supermodel._fields is None
    True

    >>> supermodel.CCEmails
    'hong.kong.phooey@senaite.com'

    >>> fields = supermodel._fields
    >>> "CCEmails" in fields
    True

    >>> supermodel.Client
    <SuperModel:UID(...)>

    >>> supermodel._fields is fields
    True


Wrapping a SuperModel
---------------------

A `SuperModel` can be created from another `SuperModel`. This does not nest
the models and does not wake up the object:

    >>> inner = SuperModel(sample.UID())
    >>> outer = SuperModel(inner)

    >>> outer == inner
    True

    >>> inner._instance is None
    True

    >>> outer.instance
    <AnalysisRequest at /plone/clients/client-1/Water-0001>

An already fetched instance is reused:

    >>> outer2 = SuperModel(outer)

    >>> outer2._instance is outer.instance
    True

The cached values are not shared:

    >>> outer2.data is outer.data
    False


Dangling References
-------------------

Attribute and item access on a `SuperModel` of a missing object fails with the
usual exceptions, so that defaults and template fallbacks work:

    >>> dangling = SuperModel("b" * 32)

    >>> getattr(dangling, "Fullname", "n/a")
    'n/a'

    >>> dangling.title
    Traceback (most recent call last):
    ...
    AttributeError: title

    >>> dangling["title"]
    Traceback (most recent call last):
    ...
    KeyError: 'title'

The `instance` property still raises an API error:

    >>> dangling.instance
    Traceback (most recent call last):
    ...
    APIError: No object found for UID bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb

The missing object is looked up only once:

    >>> lookups = []
    >>> get_object_by_uid = api.get_object_by_uid
    >>> def counting_get_object_by_uid(*args, **kwargs):
    ...     lookups.append(args)
    ...     return get_object_by_uid(*args, **kwargs)
    >>> api.get_object_by_uid = counting_get_object_by_uid

    >>> dangling = SuperModel("c" * 32)
    >>> [getattr(dangling, "Fullname", None) for num in range(5)]
    [None, None, None, None, None]

    >>> len(lookups)
    1

    >>> api.get_object_by_uid = get_object_by_uid


Catalog Queries
---------------

Let's count the catalog queries:

    >>> from Products.ZCatalog.Catalog import Catalog
    >>> queries = []
    >>> search_results = Catalog.searchResults
    >>> def counting_search_results(self, *args, **kwargs):
    ...     queries.append(args)
    ...     return search_results(self, *args, **kwargs)
    >>> Catalog.searchResults = counting_search_results

Waking up the object of a `SuperModel` created with a UID needs one query:

    >>> supermodel = SuperModel(sample.UID())
    >>> supermodel.getId()
    'Water-0001'

    >>> len(queries)
    1

Referenced objects are wrapped with the catalog brains returned by the getter,
so that they do not need to be looked up again:

    >>> analyses = supermodel.Analyses
    >>> del queries[:]

    >>> sorted(analysis.getKeyword() for analysis in analyses)
    ['Au', 'Cu', 'Fe']

    >>> len(queries)
    0

    >>> Catalog.searchResults = search_results


Flushing and Copying
--------------------

Flushing a `SuperModel` also resets the schema fields:

    >>> supermodel = SuperModel(sample)
    >>> supermodel.getId()
    'Water-0001'

    >>> supermodel._fields is None
    False

    >>> supermodel.flush()

    >>> supermodel._fields is None
    True

A brain that was not found before is looked up again after a flush:

    >>> sample_catalog = api.get_tool("senaite_catalog_sample")
    >>> sample_path = api.get_path(sample)
    >>> sample_catalog.uncatalog_object(sample_path)

    >>> supermodel = SuperModel(sample.UID())
    >>> supermodel.brain is None
    True

    >>> sample_catalog.catalog_object(sample, sample_path)

    >>> supermodel.brain is None
    True

    >>> supermodel.flush()

    >>> supermodel.brain
    <Products.ZCatalog.Catalog.mybrains object at ...>

A copy of a `SuperModel` has its own value cache:

    >>> import copy
    >>> supermodel = SuperModel(sample)
    >>> supermodel.getId()
    'Water-0001'
    >>> supermodel.CCEmails
    'hong.kong.phooey@senaite.com'

    >>> clone = copy.copy(supermodel)

    >>> clone.data is supermodel.data
    False

    >>> clone.data == supermodel.data
    True

    >>> clone.instance is supermodel.instance
    True


Errors in Properties
--------------------

An `AttributeError` raised inside a property of a subclass is not masked:

    >>> class BrokenModel(SuperModel):
    ...     @property
    ...     def broken(self):
    ...         return self.instance.does_not_exist
    ...     @property
    ...     def CCEmails(self):
    ...         return self.instance.does_not_exist

    >>> BrokenModel(sample).broken
    Traceback (most recent call last):
    ...
    AttributeError: ...does_not_exist...

A schema field with the same name is not returned instead:

    >>> BrokenModel(sample).CCEmails
    Traceback (most recent call last):
    ...
    AttributeError: ...does_not_exist...


Temporary Objects
-----------------

The temporary state is checked for the wrapped instance by default:

    >>> SuperModel(sample.UID()).is_temporary()
    False

    >>> SuperModel(sample.UID()).is_temporary(sample)
    False
