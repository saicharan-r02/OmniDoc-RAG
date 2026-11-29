import unittest
import os
from src.retrieval.retriever import expand_query,get_related_subjects,is_context_relevant,is_garbled_ocr
from src.utils.helpers import load_app_config,is_short_query,SUBJECT_METADATA,SUBJECT_SCOPE_CONTEXT
from src.llm.llm_client import list_engines,list_models,resolve_models


class TestOmniDocRAG(unittest.TestCase):

    def test_config_loading(self):
        cfg = load_app_config()
        self.assertIn("app",cfg)
        self.assertIn("database",cfg)
        self.assertIn("retrieval",cfg)

    def test_stm_abbreviation_expansion(self):
        expanded=expand_query("explain CN",active_subject="STM Notes")
        self.assertIn("Control Flow Graph",expanded)
        expanded_jf=expand_query("what is JF",active_subject="STM Notes")
        self.assertIn("Junction",expanded_jf)

    def test_ml_abbreviation_expansion(self):
        expanded=expand_query("explain DA",active_subject="ML notes")
        self.assertIn("Data Analysis",expanded)
        expanded_svm=expand_query("what is SVM",active_subject="ML notes")
        self.assertIn("Support Vector Machine",expanded_svm)

    def test_daa_abbreviation_expansion(self):
        expanded=expand_query("what is DA",active_subject="DAA Notes")
        self.assertIn("Design and Analysis of Algorithms",expanded)

    def test_acs_lab_expansion(self):
        expanded=expand_query("what is ACS Lab",active_subject="ACS Lab")
        self.assertIn("Advanced Communication Systems",expanded)

    def test_msf_and_cns_lab_query_expansion(self):
        msf_query=expand_query("What is Management Science?",active_subject="MSF")
        self.assertIn("Management Science and Finance",msf_query)
        cns_lab_query=expand_query("List all CNS lab experiments",active_subject="CNS Lab")
        self.assertIn("Cryptography and Network Security",cns_lab_query)

    def test_scanned_subject_scope_fallback_is_useful(self):
        self.assertIn("Management science applies",SUBJECT_SCOPE_CONTEXT["MSF"])
        self.assertIn("Economics studies",SUBJECT_SCOPE_CONTEXT["POE"])
        
    def test_case_insensitive_subject_resolution(self):
        expanded=expand_query("explain DA",active_subject="ml notes")
        self.assertIn("Data Analysis",expanded)
        expanded_acs=expand_query("what is ACS Lab",active_subject="acs lab")
        self.assertIn("Advanced Communication Systems",expanded_acs)

        long_acs_context=(
            "Experiment 1: Time Division Multiplexing in optical communication systems. "
            "Experiment 2: Optical Fiber Link Setup and attenuation measurement for signal loss."
        )
        is_rel,msg=is_context_relevant("What is ACS Lab",long_acs_context,"acs lab")
        self.assertTrue(is_rel)

    def test_economics_definition_is_not_rejected_for_related_terms(self):
        short_context="Economic principles explain how households and firms allocate scarce resources."
        is_rel,_=is_context_relevant("What is Economics?",short_context,"POE")
        self.assertTrue(is_rel)

        richer_context=(
            "Economic principles explain how households and firms allocate scarce resources. "
            "The study of demand, supply, and market equilibrium forms the core of economic analysis."
        )
        is_rel,_=is_context_relevant("What is Economics?",richer_context,"POE")
        self.assertTrue(is_rel)

    def test_no_cross_contamination(self):
        expanded = expand_query("what is CN",active_subject="Java")
        self.assertNotIn("Computer Networks",expanded)

    def test_cn_osi_concept_expansion(self):
        osi_query = expand_query("what are the 7 layers",active_subject="CN Notes")
        self.assertIn("Open Systems Interconnection",osi_query)
        self.assertIn("Application",osi_query)
        self.assertIn("Physical",osi_query)
        tcp_query = expand_query("explain TCP/IP model",active_subject="CN Notes")
        self.assertIn("TCP/IP model",tcp_query)
        self.assertIn("transport",tcp_query)

    def test_short_query_detection(self):
        self.assertTrue(is_short_query("CN"))
        self.assertTrue(is_short_query("what is DA"))
        self.assertFalse(is_short_query("explain the differences between linear and logistic regression in machine learning"))

    def test_ocr_garbage_detection(self):
        self.assertTrue(is_garbled_ocr("$$#@!!%^& 12 3"))
        self.assertFalse(is_garbled_ocr("A Control Flow Graph (CFG) is a graphical representation of control flow."))

    def test_subject_mismatch_relevance_gate(self):
        fake_java_context="Java is an object oriented language. Classes and objects encapsulate data and functions."
        is_rel,msg=is_context_relevant("Explain about Data Analysis",fake_java_context, "Java")
        self.assertFalse(is_rel)
        self.assertIn("Java Programming",msg)

    def test_subject_meta_query_relevance(self):
        fake_acs_context="Experiment 1: Time Division Multiplexing. Experiment 2: Optical Fiber Link Setup."
        is_rel,msg=is_context_relevant("What is ACS Lab",fake_acs_context,"ACS Lab")
        self.assertTrue(is_rel)

    def test_corrupt_docx_media_does_not_discard_text(self):
        try:
            from src.ingestion.loader import load_single_docx  # heavy optional deps, imported only here
        except ImportError as exc:
            self.skipTest(f"ingestion dependencies not installed: {exc}")
        paths=[
            "PDF_Data/Data structure/DS UNIT Ill.docx",
            "PDF_Data/Data structure/DS UNIT IV(2).docx",
        ]
        for path in paths:
            if os.path.exists(path):
                documents=load_single_docx(path)
                self.assertTrue(documents)
                self.assertGreater(len(documents[0].page_content),100)

    def test_nvidia_models_and_engines_are_configured(self):
        ids=[m["id"] for m in list_models()]
        for expected in (
            "nvidia/nemotron-3-ultra-550b-a55b",
            "nvidia/nemotron-3.5-lightning-30b-a3b",
            "nvidia/nemotron-3.5-bolt-e4b",
            "poolside/laguna-xs-2.1",
        ):
            self.assertIn(expected,ids)
        engine_ids=[e["id"] for e in list_engines()]
        self.assertEqual(engine_ids[0],"auto")
        for engine in list_engines():
            for model in engine["models"]:
                self.assertIn(model["id"],ids,f"engine {engine['id']} references an unknown model")

    def test_auto_engine_starts_with_the_flagship_model(self):
        self.assertEqual(resolve_models("auto")[0],"nvidia/nemotron-3-ultra-550b-a55b")
        self.assertEqual(resolve_models("fast")[0],"nvidia/nemotron-3.5-bolt-e4b")

    def test_no_groq_leftovers_in_config(self):
        cfg=load_app_config()
        self.assertEqual(cfg["llm"]["provider"],"nvidia")
        self.assertNotIn("groq",str(cfg).lower())

if __name__=="__main__":
    unittest.main()
