export default {
  id: "archimind-discord",
  name: "ArchiMind Town",
  register(api) {
    api.on("before_dispatch", async (event, ctx) => {
      if ((ctx.channelId ?? event.channel) !== "discord") return;
      const conversation = String(ctx.conversationId ?? "").replace(/^(?:discord:)?(?:channel:)?/, "");
      const message = String(ctx.messageId ?? event.messageId ?? "");
      if (!/^\d{15,21}$/.test(conversation) || !/^\d{15,21}$/.test(message)) {
        return { handled: true };
      }
      try {
        const response = await fetch(`http://127.0.0.1:${process.env.PORT || "8914"}/event`, {
          method: "POST",
          headers: {"content-type":"application/json","authorization":"Bearer " + process.env.ARCHIMIND_BRIDGE_TOKEN},
          body: JSON.stringify({conversation, message}),
          signal: AbortSignal.timeout(115000)
        });
        if (!response.ok) throw Error("Town unavailable");
        const {text} = await response.json();
        return text ? {handled:true, text} : {handled:true};
      } catch {
        return {handled:true,text:"Town could not finish that request. Please check your project before trying again."};
      }
    });
  }
};
