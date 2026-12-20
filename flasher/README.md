# Browser flasher (Phase 2)

ESP Web Tools wizard served by the server at `/flash`. It will register a node through `POST /api/admin/nodes`, then flash the firmware and write the server URL, device token and Wi-Fi credentials over Web Serial.
