"""Offline configuration checks. Only test values reach the client."""
import os
from unittest.mock import patch
import ark

def run():
    with patch.dict(os.environ),patch.object(ark,"_user_key",return_value="  fixture-user  ") as user:
        os.environ["ARK_API_KEY"]="fixture-process"
        assert ark.configured() and ark.Ark().headers["Authorization"]=="Bearer fixture-process"
        os.environ["ARK_API_KEY"]="  "
        assert not ark.configured()
        user.assert_not_called()
        del os.environ["ARK_API_KEY"]
        assert ark.configured() and ark.Ark().headers["Authorization"]=="Bearer fixture-user"
        assert "ARK_API_KEY" not in os.environ
        user.return_value=""
        assert not ark.configured()
        try:ark.Ark()
        except ValueError:pass
        else:raise AssertionError("Missing configuration was accepted")
    print("OK process override, offline mode, Windows user fallback and live recheck")

if __name__=="__main__":run()
