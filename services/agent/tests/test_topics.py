from evaluation.topics import load_topics


def test_topics_parse_with_unique_ids():
    topics = load_topics()
    assert len(topics) == 15
    assert len({topic.id for topic in topics}) == len(topics)


def test_real_topics_have_seed_queries_and_synthetic_ones_do_not():
    for topic in load_topics():
        if topic.kind == "real":
            assert 4 <= len(topic.seed_queries) <= 8, topic.id
        else:
            assert topic.seed_queries == [], topic.id
