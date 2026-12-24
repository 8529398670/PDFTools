// Extract pictures, in the browser: app/actions/extract_images.py.
const LocalExtractImages = {
  DEFAULTS: { pages: "all" , smallest: 32 },
  MAX_DEPTH: 12,
  PARTS: { gray: 1 , rgb: 3 , cmyk: 4 },
  NAMES: { "/DeviceGray": "gray" , "/G": "gray" , "/DeviceRGB": "rgb" , "/RGB": "rgb" , "/DeviceCMYK": "cmyk" , "/CMYK": "cmyk" },
  crcs: null,

  kindOf( pdf , value ) {
    const space = pdf.resolve( value );
    if ( typeof space === "string" ) return this.NAMES[ space ] || "";
    if ( !Array.isArray( space ) || space.length !== 2 ) return "";
    const family = pdf.resolve( space[ 0 ] );
    if ( family === "/ICCBased" ) return { 1: "gray" , 3: "rgb" , 4: "cmyk" }[ pdf.get( space[ 1 ] , "/N" ) ] || "";
    return { "/CalGray": "gray" , "/CalRGB": "rgb" }[ family ] || "";
  },

  // CMYK to RGB the way Pillow does it, so both engines agree.
  toRgb( data ) {
    const count = Math.floor( data.length / 4 );
    const out = new Uint8Array( count * 3 );
    for ( let at = 0 ; at < count ; at++ ) {
      const light = 255 - data[ at * 4 + 3 ];
      for ( let part = 0 ; part < 3 ; part++ ) {
        const product = data[ at * 4 + part ] * light + 128;
        out[ at * 3 + part ] = Math.max( 0 , light - ( ( ( product >> 8 ) + product ) >> 8 ) );
      }
    }
    return out;
  },

  chunk( kind , body ) {
    if ( !this.crcs ) {
      this.crcs = Array.from( { length: 256 } , ( _ , value ) => {
        for ( let bit = 0 ; bit < 8 ; bit++ ) value = value & 1 ? 0xedb88320 ^ ( value >>> 1 ) : value >>> 1;
        return value >>> 0;
      } );
    }
    const out = new Uint8Array( body.length + 12 );
    const view = new DataView( out.buffer );
    view.setUint32( 0 , body.length );
    out.set( new TextEncoder().encode( kind ) , 4 );
    out.set( body , 8 );
    let crc = 0xffffffff;
    for ( let at = 4 ; at < body.length + 8 ; at++ ) crc = this.crcs[ ( crc ^ out[ at ] ) & 255 ] ^ ( crc >>> 8 );
    view.setUint32( body.length + 8 , ( crc ^ 0xffffffff ) >>> 0 );
    return out;
  },

  async png( width , height , bits , colour , rows , row , palette ) {
    const lines = new Uint8Array( ( row + 1 ) * height );
    for ( let y = 0 ; y < height ; y++ ) lines.set( rows.subarray( y * row , ( y + 1 ) * row ) , y * ( row + 1 ) + 1 );
    const head = new Uint8Array( 13 );
    const view = new DataView( head.buffer );
    view.setUint32( 0 , width );
    view.setUint32( 4 , height );
    head.set( [ bits , colour ] , 8 );
    const packed = await LocalImages.pipe( lines , new CompressionStream( "deflate" ) );
    const parts = [ Uint8Array.from( LocalImages.PNG_SIGNATURE ) , this.chunk( "IHDR" , head ) , ...( palette ? [ this.chunk( "PLTE" , palette ) ] : [] ) ,
      this.chunk( "IDAT" , packed ) , this.chunk( "IEND" , new Uint8Array( 0 ) ) ];
    return new Uint8Array( await new Blob( parts ).arrayBuffer() );
  },

  // extract_images.picture_file: [ extension , bytes ] or null. data is as
  // decoded as qpdf can without opening a JPEG; read, its dictionary then.
  async pictureFile( pdf , ref , data , read ) {
    const get = ( key ) => pdf.get( ref , key );
    const found = get( "/Filter" );
    const filters = Array.isArray( found ) ? found.map( ( one ) => pdf.resolve( one ) ) : found === null ? [] : [ found ];
    const last = filters[ filters.length - 1 ];
    if ( last === "/DCTDecode" || last === "/JPXDecode" ) {
      const ending = last === "/DCTDecode" ? ".jpg" : ".jp2";
      if ( filters.length === 1 ) return [ ending , data ];
      if ( filters.length !== 2 || filters[ 0 ] !== "/FlateDecode" ) return null;
      try { return [ ending , await LocalImages.pipe( data , new DecompressionStream( "deflate" ) ) ]; } catch ( error ) { return null; }
    }
    const [ width , height , mask ] = [ get( "/Width" ) || 0 , get( "/Height" ) || 0 , get( "/ImageMask" ) === true ];
    const bits = mask ? 1 : get( "/BitsPerComponent" ) || 0;
    const space = mask ? "/DeviceGray" : get( "/ColorSpace" );
    if ( width < 1 || height < 1 || ![ 1 , 2 , 4 , 8 , 16 ].includes( bits ) || read[ "/Filter" ] != null ) return null;
    if ( Array.isArray( space ) && space.length === 4 && [ "/Indexed" , "/I" ].includes( pdf.resolve( space[ 0 ] ) ) ) {
      const kind = this.kindOf( pdf , space[ 1 ] );
      const row = Math.ceil( width * bits / 8 );
      if ( !kind || bits > 8 || data.length < row * height || get( "/Decode" ) !== null ) return null;
      let table = pdf.isStream( space[ 3 ] ) ? pdf.data( space[ 3 ] ) : LocalGrayscale.stringBytes( pdf.resolve( space[ 3 ] ) );
      if ( !table ) return null;
      table = table.slice( 0 , Math.min( pdf.resolve( space[ 2 ] ) + 1 , 1 << bits ) * this.PARTS[ kind ] );
      if ( kind === "gray" ) table = Uint8Array.from( Array.from( table ).flatMap( ( value ) => [ value , value , value ] ) );
      else if ( kind === "cmyk" ) table = this.toRgb( table );
      return [ ".png" , await this.png( width , height , bits , 3 , data , row , table.slice( 0 , Math.floor( table.length / 3 ) * 3 ) ) ];
    }
    let kind = this.kindOf( pdf , space );
    if ( !kind || ( kind === "rgb" && bits < 8 ) || ( kind === "cmyk" && bits !== 8 ) ) return null;
    let row = Math.ceil( width * bits * this.PARTS[ kind ] / 8 );
    if ( data.length < row * height ) return null;
    data = data.subarray( 0 , row * height );
    const decode = get( "/Decode" );
    if ( decode !== null ) {
      const wanted = LocalDrawing.numbersOf( pdf , decode ).join( " " );
      if ( wanted === Array( this.PARTS[ kind ] ).fill( "1 0" ).join( " " ) ) data = data.map( ( byte ) => 255 - byte );
      else if ( wanted !== Array( this.PARTS[ kind ] ).fill( "0 1" ).join( " " ) ) return null;
    }
    if ( kind === "cmyk" ) [ data , row , kind ] = [ this.toRgb( data ) , width * 3 , "rgb" ];
    return [ ".png" , await this.png( width , height , bits , kind === "gray" ? 0 : 2 , data , row , null ) ];
  },

  picturesOn( pdf , resources , seen , depth ) {
    const group = pdf.get( resources , "/XObject" );
    if ( !LocalDrawing.isDict( group ) || depth > this.MAX_DEPTH ) return [];
    return Object.keys( group ).sort().flatMap( ( key ) => {
      const ref = group[ key ];
      if ( !pdf.isStream( ref ) || seen.has( ref ) ) return [];
      seen.add( ref );
      const kind = pdf.get( ref , "/Subtype" );
      return kind === "/Image" ? [ ref ] : kind === "/Form" ? this.picturesOn( pdf , pdf.get( ref , "/Resources" ) , seen , depth + 1 ) : [];
    } );
  },

  // A palette kept as a stream, read with the rest.
  palettes( pdf ) {
    return Object.keys( pdf.objects ).filter( ( key ) => key.startsWith( "obj:" ) ).flatMap( ( key ) => {
      const dict = pdf.resolve( key.slice( 4 ) );
      const space = LocalDrawing.isDict( dict ) && dict[ "/Subtype" ] === "/Image" ? pdf.get( dict , "/ColorSpace" ) : null;
      return Array.isArray( space ) && space.length === 4 && pdf.isStream( space[ 3 ] ) ? [ space[ 3 ] ] : [];
    } );
  },

  async run( qpdf , source , work , options , hooks , sourceName ) {
    options = Object.assign( {} , this.DEFAULTS , options );
    hooks.progress( 0 , "" );
    const pdf = LocalWatermarks.load( qpdf , source , ( loaded ) => this.palettes( loaded ) );
    const chosen = LocalPages.parse( options.pages , pdf.pageRefs.length );
    const width = String( pdf.pageRefs.length ).length;
    const seen = new Set();
    const pageOf = new Map();
    for ( const index of chosen ) {
      for ( const ref of this.picturesOn( pdf , pdf.inherited( pdf.pageRefs[ index ] , "/Resources" ) , seen , 0 ) ) {
        if ( Math.min( pdf.get( ref , "/Width" ) || 0 , pdf.get( ref , "/Height" ) || 0 ) >= options.smallest ) pageOf.set( ref , index + 1 );
      }
    }
    const numbers = new Map();
    let made = 0;
    let skipped = 0;
    let done = 0;
    await LocalDrawing.streams( qpdf , source , pdf , Array.from( pageOf.keys() ) , "generalized" , async ( ref , data , read ) => {
      const page = pageOf.get( ref );
      const file = await this.pictureFile( pdf , ref , data , read );
      done += 1;
      if ( file === null ) { skipped += 1; return; }
      numbers.set( page , ( numbers.get( page ) || 0 ) + 1 );
      made += 1;
      const name = LocalPages.stem( sourceName ) + " - page " + String( page ).padStart( width , "0" ) + " picture " + numbers.get( page ) + file[ 0 ];
      const target = work + "/" + ( hooks.prefix || "" ) + "picture-" + made + file[ 0 ];
      await qpdf.prepare( target );
      qpdf.write( target , file[ 1 ] );
      await hooks.output( name , target , { pages: 1 , first_page: page , last_page: page , title: "" } );
      hooks.progress( done / pageOf.size , name );
    } );
    if ( !made ) throw new Error( "no_images" );
    return { images: made , skipped };
  },
};

if ( typeof module !== "undefined" && module.exports ) module.exports = { LocalExtractImages };
