from unittest import TestCase
from unittest.mock import Mock

from pyehr.core.rm.common.resource import (
    AuthoredResource, ResourceDescription, ResourceDescriptionItem, TranslationDetails,
)
from pyehr.core.rm.data_types.text import CodePhrase


class Resources(TestCase):
    en = CodePhrase("ISO_639-1", "en")
    fr = CodePhrase("ISO_639-1", "fr")

    def test_translation(self):
        details = {"en": ResourceDescriptionItem(self.en, "Example"),
                   "fr": ResourceDescriptionItem(self.fr, "Exemple")}
        desc = ResourceDescription({"name": "Author"}, "draft", details)
        translations = {"fr": TranslationDetails(self.fr, {"name": "Translator"})}
        resource = AuthoredResource(self.en, description=desc, translations=translations)
        self.assertIs(desc.parent_resource, resource)
        self.assertEqual(resource.languages_available(), ["en", "fr"])
        self.assertEqual(resource.current_revision(), "(uncontrolled)")

    def test_invalid(self):
        with self.assertRaises(ValueError):
            AuthoredResource(self.en, is_controlled=True)
        with self.assertRaises(ValueError):
            AuthoredResource(self.en, translations={"en": TranslationDetails(self.en, {})})
        with self.assertRaises(ValueError):
            ResourceDescriptionItem(self.en, "")

    def test_controlled(self):
        history = Mock(items=[object()])
        history.most_recent_version.return_value = "2"
        self.assertEqual(AuthoredResource(self.en, True, revision_history=history).current_revision(), "2")
