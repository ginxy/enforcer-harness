def make(client, user, name="Alpha"):
    result = client.call("projects.create", user=user, body={"name": name})
    assert result.status == 201
    return result.body


def test_serves__projects_create(client):
    result = client.call("projects.create", user="ann", body={"name": "A", "description": "d"})
    assert result.status == 201
    assert result.body == {"id": result.body["id"], "name": "A", "description": "d"}
    assert make(client, "ann")["description"] == ""


def test_serves__projects_get(client):
    made = make(client, "ann")
    result = client.call("projects.get", user="ann", params={"project": made["id"]})
    assert (result.status, result.body) == (200, made)


def test_serves__projects_list(client):
    first, second = make(client, "ann", "A"), make(client, "ann", "B")
    result = client.call("projects.list", user="ann")
    assert (result.status, result.body) == (200, {"items": [first, second]})


def test_owner_isolation__projects_get(client):
    made = make(client, "ann")
    result = client.call("projects.get", user="bob", params={"project": made["id"]})
    assert result.status == 404


def test_list_isolation__projects_list(client):
    make(client, "ann")
    own = make(client, "bob")
    assert client.call("projects.list", user="bob").body == {"items": [own]}
