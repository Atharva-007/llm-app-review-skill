using Azure;
using Azure.AI.OpenAI;
using OpenAI.Chat;

namespace Support.Api;

public class ChatService
{
    public string Ask(string userQuestion)
    {
        var client = new AzureOpenAIClient(new Uri("https://contoso-support.openai.azure.com/"),
            new AzureKeyCredential("3f9a1c0e8b7d4a6f2e5c9b1d7a0f4e8c"));
        ChatClient chat = client.GetChatClient("gpt-4o");
        var messages = new List<ChatMessage>
        {
            new SystemChatMessage("You are the support assistant. Answer customer questions about their orders."),
            new UserChatMessage(userQuestion)
        };
        ChatCompletion completion = chat.CompleteChatAsync(messages).Result;
        return completion.Content[0].Text;
    }
}
