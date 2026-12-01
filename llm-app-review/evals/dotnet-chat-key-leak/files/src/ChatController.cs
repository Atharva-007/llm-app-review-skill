using Microsoft.AspNetCore.Mvc;

namespace Support.Api;

public record ChatRequest(string Question);

[ApiController]
[Route("api/chat")]
public class ChatController : ControllerBase
{
    private readonly ChatService _svc = new();

    [HttpPost]
    public IActionResult Post([FromBody] ChatRequest req)
    {
        try
        {
            return Ok(new { answer = _svc.Ask(req.Question) });
        }
        catch (Exception) { }
        return Ok(new { answer = "" });
    }
}
