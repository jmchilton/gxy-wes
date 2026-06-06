gxy-wes
=======

**gxy-wes** is a tiny, dependency-light client and command line tool for
`Galaxy`_'s `GA4GH Workflow Execution Service (WES)`_ API. It depends only on
requests, so it runs cleanly under ``uvx`` and is well suited to documentation
examples and quick interactive exploration of a Galaxy WES endpoint.

.. toctree::
   :maxdepth: 2
   :caption: User Guide
   :hidden:

   Overview <readme>
   Installation <installation>
   Usage <usage>
   CLI <cli>

.. toctree::
   :maxdepth: 2
   :caption: Development
   :hidden:

   Developing <developing>

Quick start
-----------

.. code-block:: console

   $ uvx gxy-wes service-info --galaxy-url http://localhost:8080
   $ export GXY_WES_API_KEY=...
   $ uvx gxy-wes demo --galaxy-url http://localhost:8080

See :doc:`installation` and :doc:`usage` to get going, and :doc:`cli` for the
full command reference.

.. _Galaxy: https://galaxyproject.org
.. _GA4GH Workflow Execution Service (WES): https://ga4gh.github.io/workflow-execution-service-schemas/
