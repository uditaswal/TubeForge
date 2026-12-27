# SD Ep 03 — Latency, the Slow Tail, and Capacity (narration draft v1, 26 Dec 2026)

Not yet `script.lf`: scene kinds are added once the new renderer is reviewed. Lines in [brackets] describe the picture.
Method: question, one-line idea, tiny example, name it, break it, one real number.

## c00 | The average that lied

[One chat bubble: "The site is frozen." Beside it, a green dashboard: "average 198 ms".]
Your dashboard is green. The average response takes under a fifth of a second.
And a customer just wrote, your site is frozen.
Who is lying? Nobody. They are looking at different things.
Today we learn to see what that customer sees. Then we size a system for it.
[Map appears: six boxes. Speed, Percentiles, Fan-out, Waiting, Capacity, The bill.]
Six ideas. One small shop, PulsePay, all the way through.

## c01 | How slow is slow?

[A desk. A cup. A shop across town. A city far away.]
You drop your pen. You pick it up. About one second.
Now you need a pen from a shop in another city. That takes days.
A computer has the same gap. We just cannot feel it, because both are tiny.
So let's stretch time. One nanosecond becomes one second.
[Ladder builds, one rung per line.]
Reading from the processor's closest cache: about a second.
Reading from main memory: about a hundred nanoseconds. In our stretched world, under two minutes.
A random read from a solid state drive: around sixteen microseconds. That is more than four hours.
A round trip inside one data centre: around half a millisecond. Almost six days.
A round trip from California to the Netherlands and back: about a hundred and fifty milliseconds.
In stretched time, that is nearly five years.
These are old, rounded textbook figures. Your hardware will differ. The gaps are what matter.
[Big takeaway: "Distance beats speed."]
So here is the first rule. Count your trips before you tune your code.
PulsePay's checkout calls another service twenty times, one after another.
Twenty short trips inside a building is ten milliseconds. Fine.
Twenty trips across an ocean is three whole seconds. Same code. Same servers.
The fix is not a faster processor. It is fewer trips, shorter trips, or trips made together.

[Checkout timeline: twenty small blocks in a row, then the same blocks stacked side by side.]
Let's watch that checkout once.
Price first. Then stock. Then offers. Then the fraud check. Each one waits for the one before.
It is like a shopper who buys one item, walks home, and walks back for the next.
So the engineer's first move is to draw the calls on a timeline.
If a call does not need the answer before it, they can run together.
Ten milliseconds four times in a row is forty. Four at the same moment is about ten.
But notice the word about. Running together means you now wait for the slowest one.
Keep that thought. It comes back in chapter three, and it bites.
[Two ways to fetch twenty prices: twenty trips, or one trip with a list.]
The second move is batching. Ask for twenty prices in one call, not twenty calls.
One trip instead of twenty. The server does a little more work. The network does far less.
The third move is moving the answer closer. That is what caching does, and it gets its own episode.

## c02 | The average hides people

[Restaurant: many plates arrive fast, two arrive very late.]
A restaurant serves a hundred tables.
Ninety eight get food in a tenth of a second. Silly fast, stay with me.
Two tables wait five seconds.
The average is about two tenths of a second. It sounds great.
Ask those two tables how great it sounds.
[Line of one hundred bars sorted, shortest to tallest.]
So line everyone up, from fastest to slowest.
Walk to the middle. That wait is the median, also called P fifty. A tenth of a second.
Walk to number ninety nine. That wait is P ninety nine. Five seconds.
[Label appears only now: "percentile".]
P ninety nine means this. Ninety nine out of a hundred were at least this fast.
One in a hundred was slower, or just as slow.
And one in a hundred is not small. A busy shop serving a million requests a day has ten thousand of those.
Often they are your best customers. More items in the cart means more work, and a longer wait.
[Red cross over "average". Green tick on "P50 and P99".]
So watch two numbers. P fifty for the normal day. P ninety nine for the bad moment.
One trap. You cannot average percentiles from different servers.
Server A's P ninety nine and server B's P ninety nine do not average into the fleet's P ninety nine.
Merge the raw timings, or merge histograms, and then take the percentile.

[Ten numbered tiles, being sorted.]
Let's do one by hand, with ten requests. No library needed.
The times in milliseconds are ninety, one hundred, one hundred, one hundred and ten, one hundred and ten.
Then one hundred and twenty, one hundred and twenty, one hundred and thirty, one hundred and forty, and three thousand.
Add them and divide by ten. You get about four hundred milliseconds.
Look at the list again. Not one person waited four hundred milliseconds.
Nine waited far less. One waited seven times longer.
The average describes a customer who does not exist.
The median sits between the fifth and sixth tile. A hundred and fifteen. That one is real.
[Histogram grows: many short bars on the left, a thin long tail to the right.]
With millions of requests you do not keep every number. You drop each one into a bucket.
Under fifty milliseconds. Under a hundred. Under two hundred. Under five hundred. And so on.
Counting buckets is cheap, and buckets from many servers can be added together.
That is why monitoring tools keep histograms.
The catch is precision. If your bucket is wide, your percentile is only a rough answer.
Put bucket edges near the numbers you care about.

## c03 | One slow helper slows everyone

[One waiter asks one cook. Then asks a hundred cooks and waits for all.]
Ask one friend to reply. Usually they are quick. Once in a hundred times, they are slow.
Now plan a trip with a hundred friends. You cannot book until every single one replies.
How often are you stuck waiting?
[Guess prompt, then the answer counts up.]
Not one percent. About sixty three percent.
Here is why. The chance one friend is quick is ninety nine in a hundred.
All hundred must be quick. So multiply zero point nine nine by itself a hundred times.
You get about zero point three seven. The rest of the time, someone is slow.
[Name: "tail latency amplification".]
Engineers call this tail latency amplification.
Dean and Barroso made it famous in a paper called The Tail at Scale.
Your page does the same thing. It asks for the cart, the price, the offers, the stock, the fraud score.
With twenty such calls, about eighteen percent of page loads hit at least one slow one.
That is if each call is slow independently. Real slowness often comes in bunches, so measure.
[Diagram: fan-out, one box turns red, whole page turns red.]
What can you do? Three honest options.
First, ask fewer helpers. Join the calls, or cache the answer.
Second, set a deadline. If offers are late, show the page without offers.
Third, for safe reads, send a second request when the first one is slow, and take whichever answers first.
That is called a hedged request. It costs extra load, so send it only for the slow few.
[Red cross: "never hedge a payment".]
And never do it blindly on a payment. Two requests can mean two charges.

[A budget bar of 300 milliseconds being spent.]
A deadline works like pocket money.
Say the checkout page gets three hundred milliseconds. That is our choice, not a law.
The cart takes sixty. Price takes forty. The fraud check takes eighty.
That leaves a hundred and twenty for everything else.
Pass the remaining time down with each call. Then a service deep inside knows when to stop.
Without that, a service keeps working on an answer that nobody is waiting for.
Wasted work on a busy system makes the next request slower too.
[Two lists: must have, nice to have.]
Then sort your calls into two lists. Must have, and nice to have.
The price is must have. The "you may also like" shelf is nice to have.
If the shelf is late, hide it. The customer still pays. Nobody writes to support about a missing shelf.

## c04 | The queue you did not plan

[A coffee shop. People walk in. Cups take time.]
People walk into a coffee shop. Two every second. Each order takes five seconds.
How many people are inside, waiting or being served?
Ten. Two a second, times five seconds.
[Formula builds one coloured term at a time.]
In flight equals arrivals per second times time spent.
This is Little's Law. It holds for any stable queue, whatever the shape of the traffic.
Now PulsePay. Two hundred checkouts arrive every second. Each takes fifty milliseconds.
Two hundred times zero point zero five is ten. Ten requests in flight. Easy.
[Database turns amber, then red.]
Now the database gets slow. Each request takes two seconds. Traffic has not changed.
Two hundred times two is four hundred. Four hundred in flight.
You have one hundred workers. Where do the other three hundred go?
[Queue grows off the screen.]
A hundred workers, two seconds each, can finish only fifty requests a second.
Two hundred arrive. So the queue grows by a hundred and fifty every second.
In one minute, nine thousand people are waiting.
Nothing crashed. Nobody deployed. One thing got slower, and everything behind it piled up.
[Takeaway: "Slow is the new down."]
So protect yourself. Put a timeout on every call. Cap the queue.
When the queue is full, say no quickly. A fast no is kinder than a slow maybe.

[Retry arrows multiply around the queue.]
Now break it harder. The customers get impatient.
A request waits three seconds, gives up, and tries again.
The first try may still be sitting in your queue. Now it has a twin.
If every request is tried three times, a struggling service receives three times the work.
This is called a retry storm. The help makes the fire bigger.
So retry only a few times. Wait longer between each try. Add a little randomness.
The randomness matters. Without it, everyone returns at the same moment.
For anything that moves money, send the same request key each time.
Then the server can say, I have already done this one.
[Connection pool drawn as ten chairs.]
There is one more hidden queue. The database connection pool.
It is a row of chairs. Say ten chairs, and each query holds one for a tenth of a second.
Little's Law again. Ten divided by zero point one is a hundred queries a second.
That is the ceiling, however large the server is.
A query that slows to one second drops the ceiling to ten a second.
So when requests hang, look at how long the chairs are held before you buy more servers.

## c05 | How many servers?

[A blank napkin.]
An interviewer says, ten million requests a day. How many servers?
Do not guess. Use a napkin.
A day has about eighty six thousand seconds. Ten million divided by that is about a hundred and sixteen a second.
But people do not arrive evenly. Lunch and evenings are busy.
Assume the peak is three times the average. That is an assumption, so say it out loud.
Now we need about three hundred and fifty requests a second.
[One server box with twenty seats.]
Say one server handles twenty requests at once, and each takes a tenth of a second.
Little's Law, turned around. Twenty divided by zero point one is two hundred a second.
Three hundred and fifty divided by two hundred is under two. So two servers carry the load.
Then add one spare, because one of them will fail on your busiest day.
Three servers.
[Red cross over one server; the other two glow.]
Check it. Lose one, and two still carry the peak.
Then test it for real. A napkin finds the size of the problem. A load test finds the truth.
Do not run servers at a hundred percent. As they fill up, the wait climbs sharply.

[Napkin continues: a stack of receipts.]
Use the same napkin for storage.
Say each request leaves a two kilobyte record. That is an assumption too.
Ten million times two kilobytes is twenty gigabytes a day.
Over a year it is about seven terabytes. Keep three copies, and it is about twenty two.
Indexes and logs add more, and you would measure how much.
Now you know something useful before writing code.
One small database will not hold a year of this without a plan.
[Three numbers circled: traffic, storage, bandwidth.]
An interviewer is not testing your arithmetic. They want to see your assumptions.
Say each one. Round generously. Then say which number would change your design.
Here the storage number matters most. It tells you to decide early what to delete or move to cheap storage.

## c06 | The bill nobody drew

[Water meter on a pipe leaving a building.]
Data coming into the cloud is usually free. Data going out to the internet is metered.
It is like a water meter on the exit pipe.
PulsePay sends fifty kilobytes with each of those ten million requests.
That is five hundred gigabytes a day. About fifteen thousand a month.
[White card: the sum, with the list price and its date.]
At a United States list price near nine cents a gigabyte, that is roughly thirteen hundred dollars a month.
Prices change and differ by region. Check today's page before you quote it.
Now compress the responses, and suppose they shrink five times.
Three thousand gigabytes. About two hundred and sixty dollars.
The five is an assumption. Text such as JSON often shrinks well. Pictures that are already compressed do not.
[Takeaway: "Bytes cost money every month."]
So send fewer fields. Compress text. Put large static files behind a content delivery network.
And price it before you launch, not after the invoice.

[Three pipes with meters: to the internet, between zones, through a gateway.]
The exit to the internet is not the only meter.
Many providers also charge for traffic between zones, and for traffic through a managed gateway.
So two chatty services placed in different zones can cost money on every single call.
Spreading across zones is still a good idea, because it keeps you alive when one fails.
The point is to know you are paying, and to keep the chatter small.
[Logs pouring into a bucket.]
And watch your logs. They leave your servers too, and you pay to move and store them.
If every request writes five lines, ten million requests write fifty million lines a day.
Keep the errors. Sample the ordinary successes.

## c07 | Back to the frozen customer

[The six-box map, each box ticking as it is named.]
Remember the green dashboard and the frozen customer?
The average was fine. Their request was in the slow tail.
It made many calls, and only one had to be slow.
When one service slowed down, requests piled into a queue.
Now you can see it. Watch P ninety nine. Count your trips. Set deadlines. Cap your queues.
Size for the peak, keep a spare, and price the bytes.
[Scorecard of six, all ticked.]
Your turn. A page makes thirty independent calls, each slow one time in a hundred.
How often does the page hit at least one slow call? Work it out before you look in the comments.
Next episode, we stop asking the same question twice. Caching.
