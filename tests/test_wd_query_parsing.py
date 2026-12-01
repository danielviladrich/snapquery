"""
Created on 2024-05-04
@author: tholzheim
"""

import tempfile
import unittest

from basemkit.basetest import Basetest

from snapquery.snapquery_core import NamedQueryManager
from snapquery.wd_page_query_extractor import WikidataQueryExtractor


class TestWikidataQueryParsing(Basetest):
    """
    Test suite for the WikdataQueryExtractor class.
    Verifies that SPARQL queries can be correctly extracted from
    Wiki pages (both via Short URL resolution and direct template parsing).
    """

    def setUp(self, debug=False, profile=True):
        """
        Set up the test environment.
        Initializes a temporary NamedQueryManager and two extractor instances:
        1. lse_extractor: Tests standard wiki page behavior.
        2. wikidata_example_extractor: Tests the official SPARQL examples page.
        """
        Basetest.setUp(self, debug=debug, profile=profile)
        with tempfile.NamedTemporaryFile(delete=False) as tmpfile:
            self.nqm = NamedQueryManager.from_samples(db_path=tmpfile.name)

            self.lse_extractor = WikidataQueryExtractor(
                nqm=self.nqm,
                base_url="https://www.wikidata.org/wiki/Wikidata:WikiProject_LSEThesisProject",
                domain="wikidata.org",
                namespace="WikidataThesisToolkit",
                target_graph_name="wikidata",
                template_name=None,
                debug=self.debug,
            )
            self.wikidata_example_extractor = WikidataQueryExtractor(
                nqm=self.nqm,
                base_url="https://www.wikidata.org/wiki/Wikidata:SPARQL_query_service/queries/examples",
                domain="wikidata.org",
                namespace="examples",
                target_graph_name="wikidata",
                debug=self.debug,
            )

    def test_query_extraction(self):
        """
        Test extraction and parsing of queries from Wikidata example page and WikiProject LSEThesisProject page.
        Iterates over the defined extractors and validates query counts.
        """
        wikidata_examples = [(self.wikidata_example_extractor, 388)]  # 302 as of 2024-07-11, 388 as of 2026-10-19

        # Optional manual toggle for local testing of LSE extractor
        with_lse = False
        if with_lse:
            wikidata_examples.append((self.lse_extractor, 23))

        for extractor, expected in wikidata_examples:
            with self.subTest(extractor=extractor):
                self._test_extractor(extractor, expected)

    def test_query_with_translate_tags(self):
        """
        A translated comment in a query stays on one line when its <translate> tags are removed
        """
        wikitext = """== Query ==
{{SPARQL|query=# <translate nowrap><!--T:1002--> Count</translate>
# <translate nowrap><!--T:1003-->
Show a chart
</translate>
SELECT * { ?s <translate> ?o }
}}
"""
        extractor = self.wikidata_example_extractor
        extractor.extract_queries(wikitext)
        sparqls = [query.sparql for query in extractor.named_query_list.queries]
        self.assertEqual(["# Count\n# Show a chart\nSELECT * { ?s <translate> ?o }\n"], sparqls)

    def test_subsection_query_extracted_once(self):
        """
        A query below a subheading whose parent section holds no other query
        is extracted once under its own heading and not again under the parent
        see https://github.com/WolfgangFahl/snapquery/issues/81
        """
        wikitext = """== Entities ==
=== Entities with labels ===
{{SPARQL|query=SELECT ?item ?itemLabel WHERE { ?item rdfs:label ?itemLabel } LIMIT 10}}
"""
        extractor = WikidataQueryExtractor(
            nqm=None,
            base_url="https://akf.kgi.uni-mannheim.de/wiki/SPARQL_examples",
            domain="akf.kgi.uni-mannheim.de",
            namespace="examples",
            target_graph_name="akf",
        )
        extractor.extract_queries(wikitext)
        query_ids = [query.query_id for query in extractor.named_query_list.queries]
        self.assertEqual(["entities-with-labels--examples@akf.kgi.uni-mannheim.de"], query_ids)

    def test_query_with_pipe(self):
        """
        A | in a query does not cut the query off,
        not even before a <tvar name="1">, and named template arguments stay out of the query
        """
        wikitext = """== Property paths ==
{{SPARQL|query=SELECT * { ?item wdt:P279+|wdt:P31+ wd:Q1 ; wdt:P18|wdt:P117 ?image }|shortURL=37j}}
== Comment ==
{{SPARQL|query=SELECT * { ?item wdt:P291|wdt:P840 ?place } # <tvar name="1">?place</tvar>|highlight=1}}
"""
        extractor = self.wikidata_example_extractor
        extractor.extract_queries(wikitext)
        sparqls = [query.sparql for query in extractor.named_query_list.queries]
        expected = [
            "SELECT * { ?item wdt:P279+|wdt:P31+ wd:Q1 ; wdt:P18|wdt:P117 ?image }",
            "SELECT * { ?item wdt:P291|wdt:P840 ?place } # ?place",
        ]
        self.assertEqual(expected, sparqls)

    def test_short_url_trailing_punctuation(self):
        """
        A short url at the end of a sentence is extracted without the punctuation
        see https://github.com/WolfgangFahl/snapquery/issues/82
        """
        markup = "Map of places that have been the subject of an LSE thesis https://w.wiki/7Kj6. Table of place data"
        matches = WikidataQueryExtractor.RE_SHORT_URL_BLOCK.findall(markup)
        short_urls = [
            short_url.rstrip(WikidataQueryExtractor.SHORT_URL_TRAILING_PUNCTUATION) for _, short_url, _ in matches
        ]
        self.assertEqual(["https://w.wiki/7Kj6"], short_urls)

    def test_query_with_wiki_markup(self):
        """
        In a query {{!}} becomes | and an HTML comment is removed, the rest stays as it is
        """
        wikitext = """== Query ==
{{SPARQL|query=<!-- a
note -->SELECT * { <http://example.org/a--b> wdt:P31{{!}}wdt:P279 "{!} <!- ->" } # <- or -->}}
"""
        extractor = self.wikidata_example_extractor
        extractor.extract_queries(wikitext)
        sparqls = [query.sparql for query in extractor.named_query_list.queries]
        expected = ['SELECT * { <http://example.org/a--b> wdt:P31|wdt:P279 "{!} <!- ->" } # <- or -->']
        self.assertEqual(expected, sparqls)

    @unittest.skipIf(Basetest.inPublicCI(), "unreliable execution in CI")
    def test_wikidata_thesis_toolkit(self):
        """
        Test the Wikidata Thesis Toolkit extraction using a local file.
        This verifies the logic without relying on network calls to the wiki.
        """
        markup_file = "../snapquery/samples/WikiProject_LSEThesisProject.wiki"

        with open(markup_file, "r") as wikitext_file:
            markup = wikitext_file.read()

        extractor = self.lse_extractor
        # Passing markup explicitly avoids network call in extractor.extract_queries()
        extractor.extract_queries(wikitext=markup)

        if self.debug:
            extractor.show_queries()

        # Verify we found the expected number of queries
        expected = 23
        self.assertGreaterEqual(
            len(extractor.named_query_list.queries), expected, f"Too few queries extracted from {extractor.base_url}"
        )
        self.assertEqual(len(extractor.errors), 0, f"Errors occurred during extraction: {', '.join(extractor.errors)}")

    def test_query_argument_not_first(self):
        """
        The query is taken from the query argument, wherever it is, or else from the first argument
        """
        wikitext = """== Named ==
{{SPARQL
 | scholarly=true
 | query =SELECT * { ?s ?p ?o }
}}
== Unnamed ==
{{SPARQL|ASK { ?s ?p ?o }|label=Try it}}
"""
        extractor = self.wikidata_example_extractor
        extractor.extract_queries(wikitext)
        sparqls = [query.sparql for query in extractor.named_query_list.queries]
        self.assertEqual(["SELECT * { ?s ?p ?o }\n", "ASK { ?s ?p ?o }"], sparqls)

    def _test_extractor(self, extractor, expected: int):
        """
        Helper method to test an extractor by letting it fetch its own content.

        Args:
            extractor: The WikipediaQueryExtractor instance to test.
            expected (int): The minimum number of queries expected to be found.
        """
        if self.debug:
            print(f"extracting queries for {extractor.namespace}@{extractor.domain} ...")

        # Extractor handles fetching internally via Wikidata class if no args provided
        extractor.extract_queries()

        if self.debug:
            extractor.show_queries()
            extractor.show_errors()

        # Basic data validation on extracted queries
        for query in extractor.named_query_list.queries:
            for prop in ["name", "description", "title"]:
                value = getattr(query, prop)
                self.assertNotIn("<translate>", value, f"<translate> tag found in {prop} for {query.query_id}")

        # Test storage persistence
        extractor.store_queries()
        json_filename = f"wikidata-{extractor.namespace}.json"
        extractor.save_to_json(f"/tmp/{json_filename}")

        self.assertGreaterEqual(
            len(extractor.named_query_list.queries), expected, f"No queries extracted from {extractor.base_url}"
        )
        self.assertEqual(len(extractor.errors), 0, f"Errors occurred during extraction: {', '.join(extractor.errors)}")
