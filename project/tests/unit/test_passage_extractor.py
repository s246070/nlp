from unittest.mock import Mock

import pytest

from project.backend.llm.passage_extractor import ExtractedPassages, Passage, PassageExtractor


@pytest.fixture
def extractor():
    client = Mock()
    return PassageExtractor(client, "test-model"), client


def test_only_verbatim_unique_passages_in_original_order(extractor):
    extractor, client = extractor
    first = "Vestas won a contract."
    second = "Revenue increased."
    body = first + " " + ("context " * 12) + second
    parsed = ExtractedPassages(passages=[Passage(exact=p) for p in [second, "Invented text.", first, second, " "]])
    client.chat.completions.parse.return_value.choices = [Mock(message=Mock(parsed=parsed))]

    result = extractor.extract_passages("Vestas", "New contract", body)
    start = body.index(second)
    assert result == [{"exact": first, "prefix": ""}, {"exact": second, "prefix": body[start - 50:start]}]
    kwargs = client.chat.completions.parse.call_args.kwargs
    assert kwargs["model"] == "test-model"
    assert kwargs["response_format"] is ExtractedPassages
    assert body in kwargs["messages"][1]["content"]
    assert "Vestas" in kwargs["messages"][1]["content"]


@pytest.mark.parametrize("body", ["", "   "])
def test_empty_body_does_not_call_model(extractor, body):
    extractor, client = extractor
    assert extractor.extract_passages("Vestas", "Headline", body) == []
    client.chat.completions.parse.assert_not_called()


def test_unparsed_response_raises_error(extractor):
    extractor, client = extractor
    client.chat.completions.parse.return_value.choices = [Mock(message=Mock(parsed=None))]
    with pytest.raises(ValueError, match="parsed response"):
        extractor.extract_passages("Vestas", "Headline", "An article body.")
